# Android ARM64 build instructions

Run compiler and ISO commands inside Debian proot. Run QEMU from normal Termux if the QEMU package is installed there.

## Build
```sh
proot-distro login debian
cd /path/to/samcros-genesis-v0.5
make clean
make kernel CC=i686-linux-gnu-gcc AS=i686-linux-gnu-as LD=i686-linux-gnu-ld
python3 scripts/validate-kernel.py build/samcros-kernel.elf
```

## GRUB BIOS modules on ARM64
The host is ARM64, but the ISO target is legacy BIOS x86. Do not install an amd64 package system-wide. Download and extract its data files:
```sh
dpkg --add-architecture amd64
apt update
cd /root
apt download grub-pc-bin:amd64
mkdir -p /root/samcros/grub-x86
dpkg-deb -x grub-pc-bin_*_amd64.deb /root/samcros/grub-x86
mkdir -p /usr/lib/grub/i386-pc
cp -a /root/samcros/grub-x86/usr/lib/grub/i386-pc/. /usr/lib/grub/i386-pc/
```
Install host-side ISO utilities for the ARM64 environment:
```sh
apt install -y grub-common xorriso mtools
```
Then build:
```sh
make iso CC=i686-linux-gnu-gcc AS=i686-linux-gnu-as LD=i686-linux-gnu-ld
```

## Copy ISO to Android Downloads
From normal Termux, first run `termux-setup-storage` and grant permission. The Debian proot rootfs path depends on the Termux proot-distro installation. Locate the built ISO rather than assuming a fixed rootfs path:
```sh
find "$PREFIX/var/lib/proot-distro/installed-rootfs" -path '*/root/*/samcros-genesis-v0.5/build/samcros-genesis-v0.5.iso' -print
```
Then copy the returned exact path to:
```sh
cp 'EXACT_PATH_FROM_FIND' ~/storage/downloads/
```

## QEMU
```sh
qemu-system-i386 -machine pc -accel tcg -m 256M \
  -cdrom ~/storage/downloads/samcros-genesis-v0.5.iso \
  -boot d -nographic -serial mon:stdio -monitor none -no-reboot
```
Choose CROW Environment to use the serial shell. In `-nographic`, use the serial terminal; the VGA text display is not visible.
