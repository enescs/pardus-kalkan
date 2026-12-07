// Pardus Kalkan - çekirdek alanında çalışan eBPF izleyici.
//
// Bu dosya BCC tarafından çalışma anında derlenir ve çekirdeğe yüklenir
// (bkz. kalkan/monitor.py). Çekirdeğe yüklenmeden önce eBPF doğrulayıcısı
// (verifier) kodu denetler: sonsuz döngü, sınırsız bellek erişimi ya da
// 512 bayttan büyük yığın kullanımı varsa programı reddeder. Bu yüzden:
//   - büyük olay yapısını yığında değil, halka tamponda (ring buffer) ayırırız,
//   - kopyalanan bayt sayısını her zaman bir üst sınırla kısıtlarız.
//
// İzlenen sistem çağrıları (izleme noktaları / tracepoints):
//   openat         -> yalnızca YAZMA amaçlı açılışlar (salt okuma elenir)
//   write, pwrite64,
//   writev, pwritev -> yalnızca yazma amaçlı açılmış dosyalara yazılanlar
//   close          -> takip edilen dosya tanımlayıcısını unuturuz
//   rename(at)(2)  -> yeniden adlandırma
//   unlink(at)     -> silme

#include <uapi/linux/ptrace.h>
#include <linux/sched.h>
#include <linux/fcntl.h>
#include <linux/uio.h>

#define EV_OPEN   0
#define EV_WRITE  1
#define EV_RENAME 2
#define EV_UNLINK 3

#define PATH_LEN 256
#define DATA_LEN 256
#define MIN_UID  1000   // root ve sistem servislerinin olaylarını çekirdekte eleriz
#define WRITES_PER_FD 4 // bir tanımlayıcı için gönderilen en çok WRITE olayı (aşağıya bakın)

// Kullanıcı alanına gönderilen olay. Python tarafı aynı yapıyı okur.
struct event_t {
    u64  ts;              // olayın çekirdekteki zamanı (bpf_ktime_get_ns, CLOCK_MONOTONIC)
    u32  type;            // EV_*
    u32  pid;             // süreç numarası (thread grubu)
    u32  uid;             // kullanıcı numarası
    s32  fd;              // OPEN: dönen tanımlayıcı, WRITE: yazılan tanımlayıcı
    s32  dfd;             // göreli yol neye göre? (AT_FDCWD = -100: çalışma dizini)
    s32  dfd2;            // RENAME'de yeni ad için aynısı
    u32  size;            // WRITE: data[] içinde kaç bayt var
    char comm[16];        // program adı
    char path[PATH_LEN];  // dosya yolu (RENAME: eski ad)
    char path2[PATH_LEN]; // RENAME: yeni ad
    u8   data[DATA_LEN];  // WRITE: yazılan verinin ilk 256 baytı (entropi için)
};

// openat girişinde yolu saklayıp çıkışta (tanımlayıcı belli olunca) kullanırız.
struct open_args_t {
    const char *filename;
    s32 dfd;
};

BPF_RINGBUF_OUTPUT(events, 1 << 10);                 // 1024 sayfa = 4 MB halka tampon
BPF_HASH(pending_open, u64, struct open_args_t);     // iş parçacığı -> açılmakta olan dosya
BPF_HASH(write_fds, u64, u8, 65536);                 // (pid, fd) -> kalan WRITE olayı hakkı

static __always_inline u64 fd_key(u32 pid, u32 fd) {
    return ((u64)pid << 32) | fd;
}

static __always_inline int from_user_account(void) {
    return (u32)bpf_get_current_uid_gid() >= MIN_UID;
}

static __always_inline void fill_common(struct event_t *e, u32 type) {
    e->ts = bpf_ktime_get_ns();
    e->type = type;
    e->pid = bpf_get_current_pid_tgid() >> 32;
    e->uid = (u32)bpf_get_current_uid_gid();
    e->fd = -1;
    e->dfd = -100;
    e->dfd2 = -100;
    e->size = 0;
    e->path[0] = 0;
    e->path2[0] = 0;
    bpf_get_current_comm(&e->comm, sizeof(e->comm));
}

// ---- openat ---------------------------------------------------------------

TRACEPOINT_PROBE(syscalls, sys_enter_openat) {
    if (!from_user_account())
        return 0;
    if (!(args->flags & (O_WRONLY | O_RDWR | O_CREAT | O_TRUNC)))
        return 0;  // salt okuma: fidye yazılımı açısından ilgisiz
    struct open_args_t a = {};
    a.filename = args->filename;
    a.dfd = args->dfd;
    u64 id = bpf_get_current_pid_tgid();
    pending_open.update(&id, &a);
    return 0;
}

TRACEPOINT_PROBE(syscalls, sys_exit_openat) {
    u64 id = bpf_get_current_pid_tgid();
    struct open_args_t *a = pending_open.lookup(&id);
    if (!a)
        return 0;
    int fd = args->ret;
    if (fd >= 0) {
        u64 key = fd_key(id >> 32, fd);
        u8 budget = WRITES_PER_FD;
        write_fds.update(&key, &budget);  // bu tanımlayıcıya yapılan yazmaları izle
        struct event_t *e = events.ringbuf_reserve(sizeof(struct event_t));
        if (e) {
            fill_common(e, EV_OPEN);
            e->fd = fd;
            e->dfd = a->dfd;
            bpf_probe_read_user_str(e->path, sizeof(e->path), a->filename);
            events.ringbuf_submit(e, 0);
        }
    }
    pending_open.delete(&id);
    return 0;
}

// ---- write / close --------------------------------------------------------

// write, pwrite64 (belirli bir konuma yazma) ve writev/pwritev (birden çok
// tampondan yazma) aynı işi yapar. Yalnızca write izlenseydi, aynı fidye
// yazılımı os.pwrite() ya da writev() kullanarak tespitten kaçabilirdi.
static __always_inline int emit_write(int fd, const char *buf, u64 count) {
    u64 key = fd_key(bpf_get_current_pid_tgid() >> 32, fd);
    u8 *budget = write_fds.lookup(&key);
    if (!budget)
        return 0;  // yazmak için açtığını görmediğimiz bir tanımlayıcı (ör. terminal)
    // Her tanımlayıcı için yalnızca ilk birkaç yazmayı göndeririz. Puanlama her
    // (sinyal, dosya) çiftini bir kez sayar ve entropiye yalnızca yazmanın ilk 256
    // baytında bakar; büyük bir dosyayı 4 KB'lık parçalarla yazan bir program
    // (ör. 128 MB = 32.768 yazma) aksi hâlde servise binlerce gereksiz olay gönderir
    // ve CPU için yazan programla yarışırdı.
    if (*budget == 0)
        return 0;
    *budget -= 1;
    struct event_t *e = events.ringbuf_reserve(sizeof(struct event_t));
    if (!e)
        return 0;
    fill_common(e, EV_WRITE);
    e->fd = fd;
    u32 n = count > DATA_LEN ? DATA_LEN : (u32)count;  // doğrulayıcı bu üst sınırı görmek ister
    e->size = n;
    bpf_probe_read_user(e->data, n, buf);
    events.ringbuf_submit(e, 0);
    return 0;
}

// writev/pwritev: veri bir iovec dizisindedir; entropi için ilk tampon yeterli.
static __always_inline int emit_writev(int fd, const struct iovec *vec, u64 vlen) {
    if (vlen == 0)
        return 0;
    struct iovec first = {};
    if (bpf_probe_read_user(&first, sizeof(first), vec) != 0)
        return 0;
    return emit_write(fd, first.iov_base, first.iov_len);
}

TRACEPOINT_PROBE(syscalls, sys_enter_write) {
    return emit_write(args->fd, args->buf, args->count);
}

TRACEPOINT_PROBE(syscalls, sys_enter_pwrite64) {
    return emit_write(args->fd, args->buf, args->count);
}

TRACEPOINT_PROBE(syscalls, sys_enter_writev) {
    return emit_writev(args->fd, (const struct iovec *)args->vec, args->vlen);
}

TRACEPOINT_PROBE(syscalls, sys_enter_pwritev) {
    return emit_writev(args->fd, (const struct iovec *)args->vec, args->vlen);
}

TRACEPOINT_PROBE(syscalls, sys_enter_close) {
    u64 key = fd_key(bpf_get_current_pid_tgid() >> 32, args->fd);
    write_fds.delete(&key);
    return 0;
}

// ---- rename ---------------------------------------------------------------

static __always_inline int emit_rename(int olddfd, const char *oldname,
                                       int newdfd, const char *newname) {
    if (!from_user_account())
        return 0;
    struct event_t *e = events.ringbuf_reserve(sizeof(struct event_t));
    if (!e)
        return 0;
    fill_common(e, EV_RENAME);
    e->dfd = olddfd;
    e->dfd2 = newdfd;
    bpf_probe_read_user_str(e->path, sizeof(e->path), oldname);
    bpf_probe_read_user_str(e->path2, sizeof(e->path2), newname);
    events.ringbuf_submit(e, 0);
    return 0;
}

TRACEPOINT_PROBE(syscalls, sys_enter_rename) {
    return emit_rename(-100, args->oldname, -100, args->newname);
}

TRACEPOINT_PROBE(syscalls, sys_enter_renameat) {
    return emit_rename(args->olddfd, args->oldname, args->newdfd, args->newname);
}

TRACEPOINT_PROBE(syscalls, sys_enter_renameat2) {
    return emit_rename(args->olddfd, args->oldname, args->newdfd, args->newname);
}

// ---- unlink ---------------------------------------------------------------

static __always_inline int emit_unlink(int dfd, const char *pathname) {
    if (!from_user_account())
        return 0;
    struct event_t *e = events.ringbuf_reserve(sizeof(struct event_t));
    if (!e)
        return 0;
    fill_common(e, EV_UNLINK);
    e->dfd = dfd;
    bpf_probe_read_user_str(e->path, sizeof(e->path), pathname);
    events.ringbuf_submit(e, 0);
    return 0;
}

TRACEPOINT_PROBE(syscalls, sys_enter_unlink) {
    return emit_unlink(-100, args->pathname);
}

TRACEPOINT_PROBE(syscalls, sys_enter_unlinkat) {
    return emit_unlink(args->dfd, args->pathname);
}
