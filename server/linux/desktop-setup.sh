#!/bin/sh
# Jarvis: Desktop und Werkzeuge im simulierten Linux-PC einrichten (läuft einmal beim ersten Start, von cloud-init, als root).
# Passt sich der Linux-Familie an: Debian/Ubuntu (apt), Fedora/Rocky/Alma/CentOS (dnf), openSUSE (zypper), Arch (pacman).
# Ergebnis: Xfce-Desktop, automatische Anmeldung als "jarvis", deutsche Sprache/Tastatur, Werkzeuge für den Jarvis-Agenten.
set -u
. /etc/os-release
LOC="${1:-de_DE.UTF-8}"
FAM=""
case " ${ID:-} ${ID_LIKE:-} " in
  *" debian "*|*" ubuntu "*) FAM=apt ;;
  *" fedora "*|*" rhel "*|*" centos "*) FAM=dnf ;;
  *" suse "*|*" opensuse "*) FAM=zypper ;;
  *" arch "*) FAM=pacman ;;
esac
echo "Jarvis: richte $PRETTY_NAME ein ($FAM)"
each() { cmd="$1"; shift; for p in "$@"; do $cmd "$p" >/dev/null 2>&1 || echo "  (nicht da: $p)"; done; }   # ein fehlendes Paket hält nichts auf

case "$FAM" in
  apt)
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -q
    apt-get install -y -q xfce4 xfce4-terminal lightdm lightdm-gtk-greeter xserver-xorg dbus-x11 python3 python3-gi gir1.2-atspi-2.0 at-spi2-core
    each "apt-get install -y -q" xfce4-taskmanager mousepad ristretto galculator thunar xdotool wmctrl xclip x11-xserver-utils locales-all fonts-dejavu \
      qemu-guest-agent openssh-server "linux-modules-extra-$(uname -r)"
    [ "$ID" = debian ] && each "apt-get install -y -q" firefox-esr
    apt-get remove -y -q light-locker xfce4-screensaver >/dev/null 2>&1 ;;
  dnf)
    if [ "$ID" != fedora ]; then   # Rocky, Alma, CentOS: Xfce und Werkzeuge kommen aus EPEL
      dnf install -y epel-release >/dev/null 2>&1 || dnf install -y "https://dl.fedoraproject.org/pub/epel/epel-release-latest-$(rpm -E %rhel).noarch.rpm"
      dnf config-manager --set-enabled crb >/dev/null 2>&1 || dnf config-manager setopt crb.enabled=1 >/dev/null 2>&1 || true
    fi
    dnf install -y @xfce-desktop-environment >/dev/null 2>&1 || dnf groupinstall -y "Xfce" "base-x" || dnf group install -y xfce-desktop
    each "dnf install -y" lightdm lightdm-gtk xorg-x11-server-Xorg dbus-x11 python3 python3-gobject at-spi2-core xdotool wmctrl xclip xrandr \
      mousepad ristretto galculator Thunar xfce4-terminal xfce4-taskmanager glibc-langpack-de langpacks-de dejavu-sans-fonts firefox qemu-guest-agent openssh-server
    dnf remove -y xfce4-screensaver light-locker >/dev/null 2>&1 ;;
  zypper)
    zypper -n --gpg-auto-import-keys ref >/dev/null 2>&1
    zypper -n in -t pattern xfce || zypper -n in xfce4-session xfdesktop xfwm4 xfce4-panel
    each "zypper -n in" lightdm lightdm-gtk-greeter xorg-x11-server dbus-1-x11 python3 python3-gobject typelib-1_0-Atspi-2_0 at-spi2-core xdotool wmctrl xclip \
      xrandr mousepad ristretto galculator thunar xfce4-terminal xfce4-taskmanager glibc-locale dejavu-fonts MozillaFirefox qemu-guest-agent openssh
    [ -f /etc/sysconfig/displaymanager ] && sed -i 's/^DISPLAYMANAGER=.*/DISPLAYMANAGER="lightdm"/' /etc/sysconfig/displaymanager
    update-alternatives --set default-displaymanager /usr/lib/X11/displaymanagers/lightdm >/dev/null 2>&1 ;;
  pacman)
    pacman -Syu --noconfirm >/dev/null
    pacman -S --noconfirm --needed xfce4 lightdm lightdm-gtk-greeter xorg-server python python-gobject at-spi2-core
    each "pacman -S --noconfirm --needed" xfce4-goodies galculator xdotool wmctrl xclip xorg-xrandr ttf-dejavu firefox qemu-guest-agent openssh
    sed -i "s/^#\(${LOC%%.*}\.UTF-8\)/\1/; s/^#\(en_US\.UTF-8\)/\1/" /etc/locale.gen && locale-gen >/dev/null ;;
  *) echo "Unbekannte Linux-Familie, nur Agent ohne Desktop" ;;
esac

# Automatische Anmeldung (manche Systeme verlangen die Gruppe "autologin")
getent group autologin >/dev/null || groupadd -r autologin
usermod -aG autologin jarvis 2>/dev/null || gpasswd -a jarvis autologin >/dev/null 2>&1
mkdir -p /etc/lightdm/lightdm.conf.d /mnt/shared /etc/jarvis
grep -q ' /mnt/shared ' /etc/fstab || echo 'shared /mnt/shared 9p trans=virtio,version=9p2000.L,nofail 0 0' >> /etc/fstab
mount /mnt/shared 2>/dev/null
chown -R jarvis /opt/jarvis
command -v firewall-cmd >/dev/null && { firewall-cmd --permanent --add-port=8770/tcp; firewall-cmd --permanent --add-service=ssh; } >/dev/null 2>&1   # Agent erreichbar
for s in lightdm qemu-guest-agent sshd ssh; do systemctl enable "$s" >/dev/null 2>&1; done
systemctl enable --force lightdm >/dev/null 2>&1
systemctl set-default graphical.target
systemctl enable jarvis-agent.service
echo "Jarvis: fertig, Neustart"
