# Your part: setting up the Pardus test VM

This guide sets up a Pardus 25 virtual machine (VM) that Claude can reach over SSH
to install and test Pardus Kalkan. You do it once. It takes about 30–40 minutes,
most of which is waiting for downloads and the installer.

**Why you do these steps and not Claude:** they need Windows admin approval, a
password you choose, or a download from a new site. Everything after step 6 is
done by Claude over SSH.

**Hardware plan (light on the laptop):** your laptop has 16 GB RAM and a 14-core
CPU. The VM gets **4 GB RAM and 2 CPU cores**, and a disk that grows as needed (max
30 GB, about 10 GB in practice) on drive `F:`. Windows keeps 12 GB and 12 cores.
Shut the VM down when you aren't testing; then it uses nothing.

---

## Step 1 — Install VirtualBox

1. Open <https://www.virtualbox.org/wiki/Downloads> and click **Windows hosts**.
2. Run the downloaded installer. Accept the defaults.
   - If it warns about **"Missing Dependencies Python Core / win32api"**, click
     **Yes**. That only affects Python scripting of VirtualBox, which we don't use.
   - It warns that the network will reset briefly. That is normal; click **Yes**.
   - Windows asks for admin permission and may ask to install "Oracle" device
     drivers. Approve both.
3. Check that it worked. In PowerShell, run:

```powershell
& "C:\Program Files\Oracle\VirtualBox\VBoxManage.exe" --version
```

It should print a version number like `7.1.x`. If it says the file is not found,
VirtualBox went to a different folder: tell Claude where.

## Step 2 — Download Pardus 25 Xfce

1. Open <https://pardus.org.tr> → **İndir** and download **Pardus 25 XFCE** (the
   `.iso` file, about 3–4 GB).
2. Make a folder `F:\VM` and move the ISO there. Rename it to
   `pardus-25-xfce.iso` so the commands below work without changes.

```powershell
New-Item -ItemType Directory -Force F:\VM
```

## Step 3 — Create the VM

Run each command below one at a time in PowerShell. Each line explains what it does.

**3a. Create and register an empty VM** called `PardusKalkan`. Pardus is based on
Debian, so we tell VirtualBox it is a 64-bit Debian:

```powershell
& "C:\Program Files\Oracle\VirtualBox\VBoxManage.exe" createvm --name PardusKalkan --ostype Debian_64 --basefolder F:\VM --register
```

**3b. Give it 4 GB RAM and 2 CPUs, turn off audio and USB (not needed), and set up
networking.** The network is "NAT": the VM can reach the internet through your
laptop. The `natpf1` part forwards port 2222 on your laptop to the VM's SSH port
22, and only for `127.0.0.1`, so nobody else on the library Wi-Fi can reach it:

```powershell
& "C:\Program Files\Oracle\VirtualBox\VBoxManage.exe" modifyvm PardusKalkan --memory 4096 --cpus 2 --vram 64 --graphicscontroller vmsvga --audio-enabled off --usb-ohci off --nic1 nat --natpf1 "ssh,tcp,127.0.0.1,2222,,22"
```

**3c. Create a 30 GB virtual disk.** It is "dynamic": it only takes the space the VM
actually uses:

```powershell
& "C:\Program Files\Oracle\VirtualBox\VBoxManage.exe" createmedium disk --filename F:\VM\PardusKalkan\PardusKalkan.vdi --size 30000 --format VDI
```

**3d. Add a disk controller and plug in the disk and the Pardus ISO** (the ISO acts
as an installer DVD):

```powershell
& "C:\Program Files\Oracle\VirtualBox\VBoxManage.exe" storagectl PardusKalkan --name SATA --add sata --controller IntelAhci
```

```powershell
& "C:\Program Files\Oracle\VirtualBox\VBoxManage.exe" storageattach PardusKalkan --storagectl SATA --port 0 --device 0 --type hdd --medium F:\VM\PardusKalkan\PardusKalkan.vdi
```

```powershell
& "C:\Program Files\Oracle\VirtualBox\VBoxManage.exe" storageattach PardusKalkan --storagectl SATA --port 1 --device 0 --type dvddrive --medium F:\VM\pardus-25-xfce.iso
```

**3e. Start it.** A VM window opens:

```powershell
& "C:\Program Files\Oracle\VirtualBox\VBoxManage.exe" startvm PardusKalkan
```

If it fails with an error about **VT-x / AMD-V**, hardware virtualization is off in
your BIOS. Tell Claude and we'll go through enabling it.

You can also do all of step 3 in the VirtualBox window (New → name, ISO, 4096 MB,
2 CPUs, 30 GB disk) if you prefer clicking; the result is the same. Then add the
port forward under Settings → Network → Advanced → Port Forwarding (Host IP
`127.0.0.1`, Host Port `2222`, Guest Port `22`).

## Step 4 — Install Pardus inside the VM

In the VM window, the Pardus live desktop or boot menu appears. Choose the
install option. Inside the VM, your mouse is captured; press the **right Ctrl**
key to release it back to Windows.

The installer asks the following. Recommended answers:

| Screen | Answer |
|---|---|
| Language | Türkçe |
| Location | Europe / Istanbul |
| Keyboard | Turkish (Q) |
| Partitions | **Erase disk** ("Diski sil"). This only erases the empty 30 GB *virtual* disk from step 3c, not your laptop. |
| Name | anything |
| **Username** | **`kalkan`** (the test scripts assume this name; if you pick another, tell Claude) |
| Computer name | `pardus-kalkan` |
| Password | Your choice. Keep it to yourself; Claude never needs it. |
| Log in automatically | Yes. That saves typing the password every time you start the VM. |

When it finishes, choose **Restart**. If the installer starts again instead of
the new system, remove the ISO from the VM window menu: **Devices → Optical
Drives → Remove disk**, then restart.

## Step 5 — Prepare Pardus (inside the VM)

Log in and open a terminal (menu → **Terminal**). Run these commands one at a time.
`sudo` asks for your password; that is you typing it, which is fine.

**5a. Update the system.** Kalkan's kernel monitor is compiled against the running
kernel, so the kernel and its headers must be current and the same version:

```
sudo apt update && sudo apt full-upgrade -y
```

**5b. Restart the VM** so it runs the newest kernel:

```
sudo reboot
```

**5c. After the restart, open a terminal again and install the SSH server** (so
Claude can connect) **and the kernel headers** (needed by eBPF):

```
sudo apt install -y openssh-server linux-headers-$(uname -r)
```

**5d. Allow `sudo` without a password, only on this test VM.** Claude installs the
package and runs tests that need root, and it must not need your password. The
line goes into a separate file so you can undo it with
`sudo rm /etc/sudoers.d/90-kalkan-test`. Never do this on a real computer.

```
echo "$USER ALL=(ALL) NOPASSWD:ALL" | sudo tee /etc/sudoers.d/90-kalkan-test && sudo chmod 440 /etc/sudoers.d/90-kalkan-test
```

## Step 6 — Let Claude in with an SSH key (on Windows)

An SSH key is a pair of files: a private key that stays on your laptop and a public
key you put in the VM. Whoever has the private key can log in without a password.

**6a. Create the key pair** on Windows (PowerShell). When it asks for a
passphrase, **press Enter twice** (empty), so Claude can use it unattended:

```powershell
ssh-keygen -t ed25519 -f "$env:USERPROFILE\.ssh\kalkan_vm" -C "kalkan-test-vm"
```

**6b. Copy the public key into the VM.** The VM must be running. This asks for your
VM password once (you type it) and appends the key to `~/.ssh/authorized_keys`
in the VM. If it asks "Are you sure you want to continue connecting", type `yes`.

```powershell
Get-Content "$env:USERPROFILE\.ssh\kalkan_vm.pub" | ssh -p 2222 kalkan@127.0.0.1 "mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys"
```

**6c. Test it.** It must print `TAMAM` without asking for any password:

```powershell
ssh -i "$env:USERPROFILE\.ssh\kalkan_vm" -p 2222 kalkan@127.0.0.1 "sudo -n true && echo TAMAM"
```

## Step 7 — Take a clean snapshot

A snapshot saves the whole VM state, so after a test we can roll back to a clean
system in seconds. Shut the VM down first (in Pardus: menu → Shut Down), then run:

```powershell
& "C:\Program Files\Oracle\VirtualBox\VBoxManage.exe" snapshot PardusKalkan take temiz-kurulum --description "Pardus 25, guncel, SSH acik, Kalkan yok"
```

Then start the VM again (step 3e) and leave it running.

## Step 8 — Tell Claude

Send a message saying you're done, and mention:

- whether step 6c printed `TAMAM`,
- your username, if it is not `kalkan`.

## Troubleshooting

| Problem | Fix |
|---|---|
| A green turtle icon appears in the VM window, and the VM is slow | Windows Hyper-V is active and VirtualBox runs on top of it. It still works, just slower. You can leave it. |
| `ssh: connect to host 127.0.0.1 port 2222: Connection refused` | The VM isn't running, step 5c wasn't done, or the port forward from step 3b is missing. |
| `Permission denied (publickey,password)` in 6c | Step 6b didn't work; run it again. |
| `sudo: a password is required` in 6c | Step 5d didn't work; run it again inside the VM. |
| Laptop fan gets loud | Close other heavy apps. The VM is limited to 2 cores, so it can't use the whole CPU. |
