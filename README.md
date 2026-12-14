# Homelab: serwer plików i kopie zapasowe

Całość działa w maszynach wirtualnych: Proxmox VE uruchomiony w VMware Workstation, a w nim dwa serwery Ubuntu. Jedna maszyna udostępnia pliki (Samba), druga przechowuje jej kopie zapasowe.

## Architektura

```
Windows 10 (host, klient Samby)
 └─ VMware Workstation (sieć NAT 192.168.106.0/24, brama 192.168.106.2)
     └─ pve: Proxmox VE (192.168.106.10)
         ├─ nas:    Ubuntu Server 24.04 LTS, serwer plików (192.168.106.20)
         └─ backup: Ubuntu Server 24.04 LTS, cel kopii zapasowych (192.168.106.21)
```

| Maszyna | Rola | Adres | Zasoby |
|---|---|---|---|
| `pve` | hypervisor Proxmox VE 9.3.1 w VMware Workstation 26H1 | 192.168.106.10 | 6 vCPU, 16 GB RAM, 150 GB |
| `nas` | serwer plików (Samba), źródło kopii | 192.168.106.20 | 2 vCPU, 2 GB RAM, 20 GB |
| `backup` | cel kopii zapasowych | 192.168.106.21 | 2 vCPU, 2 GB RAM, 20 GB |

Do `nas` i `backup` łączę się wyłącznie przez SSH z kluczem (logowanie hasłem jest wyłączone).

## Co jest w repozytorium

```
nas/smb.conf             konfiguracja Samby (udział "projekty")
scripts/backup.py        kopia zapasowa z nas na backup (rsync przez SSH, rotacja)
scripts/healthcheck.py   kontrola dysku, logów i usług
```

## Jak to zostało zrobione

### 1. Środowisko: Proxmox w VMware
Proxmox działa jako maszyna wirtualna w VMware Workstation (wirtualizacja zagnieżdżona), więc w ustawieniach procesora maszyny włączona jest opcja *Virtualize AMD-V/RVI*, a w BIOS-ie hosta tryb SVM.

### 2. Serwer `nas`
**SSH tylko na klucz.** Osobny plik `/etc/ssh/sshd_config.d/10-hardening.conf`:

```
PasswordAuthentication no
PermitRootLogin no
```

Plik ma numer `10`, więc jest wczytywany przed domyślnym `50-cloud-init.conf` i jego ustawienia wygrywają (SSH bierze pierwszą napotkaną wartość). Poprawność sprawdzałem przez `sudo sshd -t` i `sudo sshd -T | grep passwordauthentication`. Zablokowanie hasła i roota przetestowałem z drugiego okna, zanim zamknąłem pierwszą sesję.

**Stały adres IP** (`/etc/netplan/*.yaml`):

```yaml
network:
  version: 2
  ethernets:
    ens18:
      dhcp4: false
      addresses:
        - 192.168.106.20/24
      routes:
        - to: default
          via: 192.168.106.2
      nameservers:
        addresses: [192.168.106.2]
```

Zmianę stosowałem przez `netplan try`, żeby w razie błędu konfiguracja sama się cofnęła. Dodatkowo wyłączyłem zarządzanie siecią przez cloud-init (`network: {config: disabled}`), żeby nie nadpisywał pliku.

### 3. Samba z uprawnieniami grupowymi
Udział `projekty` jest dostępny tylko dla grupy `projekty` (użytkownicy `marcin` i `jan`):

```
sudo groupadd projekty
sudo useradd -M -s /usr/sbin/nologin -G projekty jan
sudo usermod -aG projekty marcin
sudo smbpasswd -a jan && sudo smbpasswd -a marcin
sudo mkdir -p /srv/samba/projekty
sudo chown root:projekty /srv/samba/projekty
sudo chmod 2770 /srv/samba/projekty
```

Uprawnienia `2770` dają pełny dostęp właścicielowi i grupie, a bit `setgid` sprawia, że nowe pliki dziedziczą grupę `projekty`. Fragment `smb.conf`:

```
[projekty]
   path = /srv/samba/projekty
   valid users = @projekty
   read only = no
   create mask = 0660
   directory mask = 2770
```

**Testy dostępu z Windowsa:**

| Użytkownik | W grupie `projekty` | Wynik |
|---|---|---|
| `marcin` | tak | odczyt i zapis |
| `jan` | tak | odczyt i zapis, widzi i edytuje pliki `marcina` |
| `gosc` | nie | odmowa dostępu |

### 4. Serwer `backup` (klon `nas`)
Maszynę utworzyłem jako pełny klon `nas` w Proxmoxie, a następnie nadałem jej własną tożsamość: nową nazwę hosta (`hostnamectl`), nowy `machine-id`, nowe klucze SSH hosta (`dpkg-reconfigure openssh-server`) i własny stały adres.

Na `backup` kopie przyjmuje osobne konto `backupuser` (bez hasła, tylko klucz SSH) z katalogiem `/srv/backups` dostępnym wyłącznie dla niego. Maszyna `nas` loguje się tam dedykowanym kluczem `~/.ssh/id_backup`.

### 5. Kopie zapasowe: `scripts/backup.py`
Skrypt kopiuje zawartość udziału na maszynę `backup` przez `rsync` po SSH:

- każda kopia trafia do nowego katalogu z datą, np. `/srv/backups/projekty/2026-12-14_06-34-38`,
- po kopiowaniu skrypt zostawia ostatnie `KEEP` kopii (domyślnie 7), starsze usuwa,
- do usuwania kwalifikują się tylko katalogi o nazwie pasującej do wzorca daty (wyrażenie regularne), więc skrypt nie ruszy niczego, czego sam nie utworzył,
- każdy krok sprawdza kod wyjścia polecenia i w razie błędu kończy się z komunikatem.

**Test odtworzenia:**

```
mkdir ~/restore-test
rsync -a -e "ssh -i ~/.ssh/id_backup" backupuser@192.168.106.21:/srv/backups/projekty/<KATALOG>/ ~/restore-test/
diff -r /srv/samba/projekty ~/restore-test
```

Odtworzenie brakujących plików bezpośrednio do udziału, z poprawnymi uprawnieniami:

```
rsync -rtvO --ignore-existing --chmod=F660,D2770 -e "ssh -i ~/.ssh/id_backup" \
  backupuser@192.168.106.21:/srv/backups/projekty/<KATALOG>/ /srv/samba/projekty/
```

Sprawdziłem to w praktyce: usunąłem plik z udziału i odzyskałem go z kopii, z zachowaniem uprawnień `rw-rw----` i grupy `projekty`.

### 6. Kontrola stanu: `scripts/healthcheck.py`
Sprawdza zajętość dysku (próg 80%), liczbę błędów w logu systemowym z ostatnich 24 godzin (`journalctl -p err`) i stan usług (`smbd`, `ssh`). Wypisuje `OK` albo listę problemów i kończy się kodem `1`, gdy coś jest nie tak. Zadziałanie sprawdziłem, zatrzymując `smbd`: skrypt zgłosił nieaktywną usługę.

## Plan rozbudowy

- Automatyczne uruchamianie `backup.py` i `healthcheck.py` z zapisem do logów.
- Przyrostowe kopie.
- Konfiguracja obu maszyn w Ansible, żeby odtwarzać je jednym playbookiem.
- Wewnętrzny DNS i DHCP oraz własne nazwy hostów w sieci laboratorium.
- Firewall i monitoring.
- Dedykowany fizyczny sprzęt.
