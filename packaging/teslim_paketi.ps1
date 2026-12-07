# Aşama 2 teslim zip'ini oluşturur (Windows PowerShell).
#
#   powershell -ExecutionPolicy Bypass -File packaging\teslim_paketi.ps1
#
# Şartnamedeki yapı:
#   PardusKalkan.zip
#   ├── source_code/          kaynak kod (geçici dosyalar ve derleme çıktısı hariç)
#   ├── README.md
#   ├── technical_report.pdf
#   └── VIDEO_LINK.txt

$ErrorActionPreference = "Stop"
$proje = Split-Path -Parent $PSScriptRoot
$cikti = Join-Path $proje "teslim"
$klasor = Join-Path $cikti "PardusKalkan"
$zip = Join-Path $cikti "PardusKalkan.zip"

$pdf = Join-Path $proje "docs\rapor\technical_report.pdf"
$video = Join-Path $proje "VIDEO_LINK.txt"
foreach ($gerekli in @($pdf, $video)) {
    if (-not (Test-Path $gerekli)) { throw "Eksik: $gerekli" }
}

if (Test-Path $cikti) { Remove-Item -Recurse -Force $cikti }
New-Item -ItemType Directory -Force (Join-Path $klasor "source_code") | Out-Null

# Kaynak kod: yalnızca gerekli klasör ve dosyalar
$parcalar = @("kalkan", "gui", "tools", "tests", "data", "packaging", "README.md", "docs\INCELEME.md")
foreach ($p in $parcalar) {
    $hedef = Join-Path (Join-Path $klasor "source_code") $p
    New-Item -ItemType Directory -Force (Split-Path -Parent $hedef) | Out-Null
    Copy-Item -Recurse (Join-Path $proje $p) $hedef
}
# Geçici dosyaları ve bu betiğin kendi çıktısını ayıkla
Get-ChildItem -Recurse -Force (Join-Path $klasor "source_code") |
    Where-Object { $_.Name -in @("__pycache__", ".pytest_cache", "derleme") -or $_.Extension -in @(".pyc", ".deb") } |
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue

Copy-Item (Join-Path $proje "README.md") $klasor
Copy-Item $pdf (Join-Path $klasor "technical_report.pdf")
Copy-Item $video $klasor

# Compress-Archive ve .NET Framework'ün CreateFromDirectory'si yol ayırıcı olarak "\"
# yazar; Linux'taki arşiv araçları bunu uyarıyla ya da hatalı açar. Bu yüzden her
# dosyayı zip'e kendimiz, standart "/" ayırıcısıyla ekliyoruz.
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
$arsiv = [IO.Compression.ZipFile]::Open($zip, [IO.Compression.ZipArchiveMode]::Create)
try {
    Get-ChildItem -Recurse -File $klasor | ForEach-Object {
        $ad = $_.FullName.Substring($klasor.Length + 1).Replace("\", "/")
        [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($arsiv, $_.FullName, $ad) | Out-Null
    }
} finally {
    $arsiv.Dispose()
}
"Hazır: $zip ({0:N1} MB)" -f ((Get-Item $zip).Length / 1MB)
