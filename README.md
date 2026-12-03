Disclaimer: This project and all associated materials (including software, repositories, scripts, and ISO files) are provided strictly "as is" and "as available," for informational, educational, and experimental purposes only, without any express or implied warranties of any kind—including, but not limited to, fitness for a particular purpose, security, accuracy, or non-infringement. The creator and publisher make no claims regarding the safety, integrity, or audit status of any code or binaries, explicitly disclaim any expertise or maintenance obligations, and shall not be held liable for any direct, indirect, incidental, or consequential damages, security breaches, data loss, or legal issues arising from downloading, compiling, or using this material. You assume all responsibility and risk for your use of this software, and you are solely responsible for ensuring compliance with all applicable local, state, and international laws.

# PrestiumOS

PrestiumOS is a privacy-focused live operating system for USB sticks, with Tor and I2P built in. It
is built with Debian's **live-build** on Debian 13 "trixie" (amd64), with broad hardware
support: the current Debian release, kernel line and firmware set, with Secure Boot through shim and GRUB.

> **This is the `quick_qubes` branch:** a variant of Prestium made to run as a virtual machine guest
> (KVM/QEMU, VirtualBox, VMware) or in **Qubes OS**, without bare-metal firmware. This tree builds
> `Prestium-2.1.2-quick_qubes-amd64.iso` (not released; the published ISO is 2.1.1). See [quick_qubes: Prestium in a VM or Qubes OS](#quick_qubes-prestium-in-a-vm-or-qubes-os)
> for what is different and how to run it. For real hardware (a USB stick), use the `main` branch.

**Status:** the current release is Prestium **2.1.1** (2026-11-25): Prestium **2.1** with the fixes of
the November 2026 security review and the changes listed in the [CHANGELOG](CHANGELOG.md). This source
tree is *Prestium 2.1.2*, which is **not released**: there is no 2.1.2 ISO or torrent yet, only this
source, which you can build yourself. Prestium **2.1.2** adds the fixes of the December 2026 audit of the
firewall and of real-IP leaks (F-17 to F-27) and the OMEMO backup; this README describes the source
tree, and what is new in 2.1.2 is marked *(2.1.2)* (the CHANGELOG's 2.1.2 section lists all of it).
Prestium 2.1 builds on **Prestium 2.0**, a full modernization of the 2023 Prestium build, with tighter
security and new features.

- **Download:** the 2.1.1 quick_qubes release ISO through
  [`Prestium-2.1.1-quick_qubes-amd64.iso.torrent`](Prestium-2.1.1-quick_qubes-amd64.iso.torrent) (it
  doesn't have the 2.1.2 changes), or build 2.1.2 yourself from this source with
  [BUILDING.md](BUILDING.md) (`sudo ./build.sh`). The bare-metal image for a USB stick is on the `main`
  branch. Check a download as [Verify a download](#verify-a-download) says before you use it.
- **What changed:** [CHANGELOG.md](CHANGELOG.md)

## Highlights

- **Built from git:** the whole image is built from the live-build configuration here, and every
  third-party download (Tor Browser, Firefox, Node.js, The Lounge, Feather) is checked against its
  publisher's signature, in a keyring holding only that publisher's key, and a pinned SHA-256 (Tor
  Browser and Feather: the newest signed release at build time, no older than a pinned minimum; uBlock
  Origin: the newest Mozilla-signed release on addons.mozilla.org at build time). The I2P reseed
  file is checki2p.com's copy of StormyCloud's (else reseed2.i2p.net's), taken only when checki2p.com
  reports the server online; the build does not check its signature (i2pd does, before using it). If
  neither is available, the build uses the copy in this repository (`i2pseeds.su3`), which it
  signature-checks.
- **Wayland desktop** (labwc, waybar, swaylock, mako) with a restricted Wayland socket for apps:
  no screen capture, input injection or window snooping. A root broker keeps the full socket away from
  apps. The look is stock Adwaita light (GTK 2, 3 and 4, Qt through adwaita-qt, KDE apps), with a black
  top bar (Applications menu, clock, Tor and I2P status pills, a clock-sync symbol until the time is
  set, volume, network, battery, power) and a black bottom taskbar with one colour icon per window.
- **Sandboxed browsers:** Tor Browser and LibreWolf (I2P Browser) run in bubblewrap with their own empty
  network namespace. Tor Browser can reach only Tor, and LibreWolf only i2pd's HTTP proxy.
- **Browser Updater:** install the latest publisher-signed Tor Browser or I2P Browser for this session,
  over Tor or the I2P outproxy, and reset to the copy on the image.
- **Enforced AppArmor profiles** for the browsers and their launchers, Claws Mail, Gajim, OnionShare,
  Feather, LibreOffice, The Lounge (both instances), the local-only Firefox, KeePassXC, Kleopatra, Gajim
  OpenPGP Keys, Prestium Translate (and its engine), the passphrase prompt, Tor's control-port filter and the programs that open downloaded files (Loupe,
  Evince, VLC, File Roller, FeatherPad, mat2, Metadata Cleaner, Audacity); the helpers those viewers start in
  bubblewrap run in stricter inner profiles. The build fails if another profile could attach to a
  program a Prestium profile confines, and the boot checks the loaded set again. Neither Claws Mail's
  or Gajim's GnuPG nor Kleopatra may write or hard-link GnuPG's `*.conf` files, which can name helper programs.
  Audacity runs in an empty network namespace.
- **One filtered session bus per application:** each confined desktop application (the AppArmor list
  above) runs in its own mount namespace with no system bus, no Wayland broker, its own `/tmp`, and
  either no session bus or an `xdg-dbus-proxy` that allows only what its policy file lists (security
  review F-01): its own names, notifications and the tray, and for some the desktop portal's file
  chooser and links. Never systemd, dconf or another application. A file picked in the portal's file
  chooser (Gajim, OnionShare, FeatherPad, VLC) reaches the application through the document portal,
  one file at a time, without widening its AppArmor profile. A web link clicked in Gajim opens in Tor
  Browser (GIO's default inside Gajim's namespace; its AppArmor profile may start nothing else).
- **Shared folders:** the apps share two folders, `~/Downloads` (the local Firefox, Claws Mail
  and Gajim) and `~/Documents` (LibreOffice, FeatherPad, Evince, File Roller, Audacity,
  Kleopatra and Feather). Only three folders are app-specific: the I2P Browser's
  (`~/I2P Browser`), I2P Torrents' (`~/Torrents`) and Tor Browser's
  (`~/Tor Browser`); the shared apps can't write in those three. Metadata Cleaner is the exception:
  it cleans a file in place wherever you keep it in the home (never in a hidden folder, `~/bin`, a
  desktop launcher, a wallet or a password database; volumes stay read-only). The viewers, players and editors
  (Loupe, Evince, VLC, LibreOffice, FeatherPad, Audacity, mat2, Metadata Cleaner) can open files anywhere in the home
  read-only, hidden folders and those three included, so a file opens in place from the file manager;
  keys, password databases, keyrings, wallets, browser profiles, mail and chat accounts and shell
  histories stay denied, and each still saves only in its own folders. The file manager pins those
  five, labelled I2P Browser, Torrents, Tor Browser, Documents and Downloads, plus Claws Mail's
  mailbox `~/Mail`, labelled Mail. To attach a document
  you made, copy it from `~/Documents` to `~/Downloads` first: mail and chat can't read `~/Documents`.
  Volumes under `/media` are read-only for the apps (KeePassXC may save its `.kdbx` there); move files
  onto them with the file manager.
- **Network privacy:** MAC address spoofing with a guard against leaks of the real address,
  default-deny firewall that stays closed when stopped (and fails loudly if it can't close at boot;
  *(2.1.2)* until it has loaded, only root may use loopback), no system DNS, IPv6 off (the firewall drops
  all IPv6 on every interface; *(2.1.2)* NetworkManager's connection sharing is turned off again), no
  LAN access. Tor and i2pd can't reach Prestium's local services; *(2.1.2)* i2pd can't reach private,
  link-local, multicast or reserved addresses, Tor no multicast or reserved ones (bridges on your LAN
  still work). *(2.1.2)* Your programs can't reach the I2P console, the torrent client or The Lounge
  either: only the local-only Firefox can, which runs as its own system user (`prestium-localweb`),
  started for you by the desktop. It opens Prestium's pages as tabs of one window, with the desktop's
  GTK theme and The Lounge's notifications. It follows the GNOME color-scheme setting
  (`org.gnome.desktop.interface color-scheme`) as it is when the browser starts; Prestium's default is
  the light Adwaita look and has no dark-mode switch, so the browser is dark only if you set it
  yourself (`gsettings set org.gnome.desktop.interface color-scheme prefer-dark`) and then close and
  open the browser again. Files it saves land in `~/Downloads` (the desktop moves them there from the
  browser's own folder; if *Save Page As* saves a page complete with its files, only the page itself is
  moved and its `*_files` folder stays in that folder, `/var/lib/prestium-localweb-downloads`, which you
  can read but not change), and its file picker is a dialog of the desktop's: only the file you choose
  there is given to the browser, which still sees no folder of yours. It reaches the I2P console only
  through a filter (`prestium-i2pconsole-proxy`, its own system user, the only one the firewall lets
  reach the console) that signs in for it and takes this computer's address out of the pages (below).
  In the terminal, `http_proxy` and `https_proxy` point to i2pd (127.0.0.1:4450), an I2P-only proxy with
  no outproxy, so command-line tools reach `.i2p` sites only. For clearnet, use Tor
  (`curl --socks5-hostname 127.0.0.1:9050`) or the I2P outproxy (`curl -x http://127.0.0.1:4444`).
- **Tor Connection Assistant:** Direct, Snowflake, WebTunnel, obfs4 and meek, with bootstrap progress,
  Cancel, Retry and Revert at any point. Every change (Apply, Cancel, Revert, Reconnect) goes through
  the Wayland broker and is confirmed in a dialog only the person at the screen can answer, as for the
  I2P settings, so another program can't move Tor onto its own bridge or stop it; sudo allows only
  reading the status.
- **Tor Monitor (Nyx)** *(2.1.2)* reaches Tor only through Prestium's control-port filter, onion-grater, with a
  profile of its own, made from what Nyx 2.1 and stem actually send. It shows bandwidth graphs,
  circuits (with their relays), Tor's connections to relays, Tor's log and STREAM events in the log
  panel, the configuration and the torrc, and `n` asks for a new identity. What it can't see: Tor's
  guess of your public address, the relay fingerprint, the whole torrc as text, your entry guards
  list, onion services, bridge lines and other secret options (bridges, proxies and their passwords,
  your own addresses, onion service directories); STREAM events and circuits come without the
  destination host (it reads `[scrubbed]:PORT`) and without Tor Browser's per-site isolation names.
  It can't change Tor: no settings, no saving or reloading the torrc, no other signals, no onion
  services. Any program of yours could start Nyx and read its screen, which is why the profile stays
  this narrow. (Your bridge lines are also in `/etc/tor/torrc.d/50-prestium-assistant.conf`, which
  the Tor Connection Assistant reads to show you your bridges.) *(2.1.2)* Its window has Prestium's look:
  a PRESTIUM banner while Nyx starts and after it quits, a one-row wordmark above Nyx's header
  (" PRESTIUM  Tor Monitor - control port filtered by onion-grater"), Prestium's colours and the title
  *Prestium · Tor Monitor (Nyx)*. Its settings are in `/usr/share/prestium/nyx/nyxrc`: graphs titled
  *Tor bandwidth* and so on, Prestium's log colours, no relay cache in your home (`~/.nyx`), no
  interpreter page, and `q` quits at once; `prestium-nyx -c FILE` uses your own nyxrc instead. None of
  this changes what Nyx asks of Tor or what the filter lets through.
- **Time over Tor:** the clock is set from three pools of onion web servers (on Kicksecure's sdwdate
  design: median of three, Tor consensus check, never before the build date), re-synced at random
  intervals, and moved by a random offset at boot. No NTP and no clearnet time sources.
- **I2P:** i2pd with a per-boot port (*(2.1.2)* closed again in the firewall when i2pd stops, and only
  i2pd may answer on it), signature-checked reseeding (over Tor or from a file), I2P mail
  (Claws Mail, which asks for your postman account on first start and generates Ed25519/Curve25519
  OpenPGP keys), IRC, torrents and Feather on I2P.
  The **I2P Connection Assistant** sets tunnel hops (1 to 7, default 3) for every tunnel, the SOCKS
  outproxy behind 127.0.0.1:4447 included (*(2.1.2)*; in 2.1.1 it stayed at 1 hop), the share level and the
  outproxy (Acetone by default, StormyCloud, or your own), each change confirmed at the screen, and
  reseeds. To get the browser going sooner after boot, i2pd keeps only 38 tunnels ready: 2+2 for the browser proxy, 1+1 for most other services, and i2pd's
  default 5+5 for the torrent client. Torrents (I2P) announces to I2P's usual open trackers (postman,
  DgTrack, InsulaOcculta, skank, atia, dg2) as well as the DHT, so magnet links without a tracker still find
  peers. *(2.1.2)* To add a `.torrent` file, open it with *Torrents (I2P)* from the file manager (or run
  `prestium-torrents FILE`) and confirm, or pick it in the page's own file dialog (the desktop's; only
  that file is given to the browser). Dropping a file from the file manager onto the page is not one of
  these ways: the browser can't read your folders. (In 2.1.1 the page's *Add .torrent* button opens
  `.torrent` files from the I2P Browser's download folder, read-only.) Torrents keep their list and progress across i2pd restarts (persistent destination and
  DHT peer list), on the Connection Assistant's hops (default 3). i2pd relays
  other people's traffic at the *Low* share level by default (`i2pd.conf`: bandwidth class L, 32 KB/s,
  at most 30 % of it for relaying; floodfill off); the assistant also offers Medium (50 % of 64 KB/s)
  and High (80 % of 128 KB/s).
  **What I2P shows about you:** unlike Tor's client mode, i2pd is a router. It publishes this
  computer's public IP address and its per-boot port in the I2P network database, where anyone can
  look them up, and it relays other people's tunnels through that address (at the share level you
  pick). Running Tor and I2P from the same IP address also lets someone who watches both networks link
  the two: the I2P router's published address is the address your Tor connections come from. I2P
  hides what you do and whom you talk to, not that this address runs I2P. If that matters, don't
  start Prestium on that network, or connect through one whose address you don't mind being seen.
  **The I2P console without your address** *(2.1.2)*: the console (*I2P Router Console*) opens through a
  filter that removes, before the page reaches the browser, the external address table (NTCP2 and SSU2,
  IPv4 and IPv6, address and port), the Router Ident (anyone can look the router's address up by it),
  this computer's address and router hash wherever else they appear (IPv6 in any written form), and on
  every page but *Transports* every other IP address that isn't loopback: IPv4 (a dotted number right
  after "version" stays) and IPv6 in any written form (in brackets, shortened with `::` or written out
  in full, with an IPv4 tail or a zone id). *Transports* still lists the routers yours is connected to,
  with their addresses (they are other people's, and yours is removed there too). Network status
  ("OK", "Firewalled"), router caps, traffic and tunnels stay. The console's *Set log level* command
  is refused (detailed logs record addresses). If the filter can't check a page, it shows an error
  instead of the page. So the window, a screenshot or a screen share of it doesn't show the address in
  what i2pd 3.0.0 prints today; an address in a form the filter doesn't recognise could still show,
  and i2pd's own logs (`/var/log/i2pd`, the *Logs* viewer) and the network database still hold it.
- **Messenger (Gajim):** Tor and I2P proxies ready to use. Gajim ships Tor
  (SOCKS5 127.0.0.1:9050) plus I2P (SOCKS5 127.0.0.1:4447 and HTTP 127.0.0.1:4444) proxy
  profiles, with Tor as the global default; choose another per account in Account Settings.
  Gajim keeps a saved account password in its own settings (`~/.config/gajim/settings.sqlite`, not
  encrypted), never in GNOME Keyring, which its sandbox can't reach: `/etc/gajim/app-overrides.json`
  turns `use_keyring` off for every profile. Untick *Save password* in the account settings to type it
  at each start instead.
  Its menu entry is plain *Gajim*. OpenPGP (the OpenPGP plugin) keeps one keyring per account under
  `~/.local/share/gajim/openpgp/`, separate from `~/.gnupg`; its gpg runs offline in its own profile.
- **Gajim OpenPGP Keys** (*Communication* menu, after Gajim): one window for the keys Gajim's OpenPGP
  plugin uses. Pick an account (read from Gajim's settings, or type your address) to see its key: the
  fingerprint, user IDs, expiry and a plain status (Ready, Missing xmpp: user ID, Expired, Revoked, Key
  created in the future, No ownertrust, Multiple secret keys, No key). **Check** lists every test with
  a fix: clock, folder permissions (700), one secret key, not revoked or expired, the exact
  `xmpp:<address>` user ID Gajim reads, encryption and signing, ownertrust. **Generate key…** makes
  a key the way Gajim does (Ed25519/Curve25519, no expiry, user ID `xmpp:<address>`; a passphrase is
  optional). **Import from Kleopatra…** copies a key from `~/.gnupg` into Gajim's keyring and adds the
  `xmpp:` user ID to the copy; Kleopatra's keyring is only read (gpg works on a temporary copy, the
  secret key files are copied as they are, still protected by their passphrase). Each key card can add,
  revoke or promote user IDs, mark the key as your own, delete it, or **Back up…** to a new
  `*.gajim-key.asc` file in `~/Documents` or on a USB stick (a key without a passphrase is
  encrypted with one you choose); **Import backup file…** restores it. Quit Gajim before changing
  keys: the window warns when it is running. `prestium-gajim-keys --check [name@server]` prints the
  same report in a terminal. Passphrases are typed only into GnuPG's own prompt. The tool runs under
  its own enforced AppArmor profile with no network, and can't check that your server has your
  public key (Gajim's XML console shows the publish). **Contacts' keys** lists the contacts' keys
  Gajim has received and Gajim's trust in each. When Gajim says *"Not Trusted: There was no trusted
  and active key found"*, look there. Either the contact has not published a key yet (they must set up
  OpenPGP, and you must be in each other's contact list), or their current key is *Not Decided*.
  Gajim trusts only a contact's first key by itself; a key that replaces an earlier one waits for
  you. Compare the fingerprint with your contact, then press **Trust…** (with Gajim closed). In Gajim
  itself, press the shield button next to the message box, click the key's icon and pick
  *Verified*. User ID buttons read **Revoke user ID…** (the key keeps working). The `xmpp:` user ID
  Gajim needs has none. **Delete key…** removes the whole key.
  **OMEMO device** *(2.1.2)*: Gajim keeps each account's OMEMO device ID, identity key, prekeys, sessions and
  contacts' trust in `~/.local/share/gajim/omemo_<address>.db`; on a live boot without persistence it
  is gone at shutdown, Gajim makes a new device and every contact sees a new fingerprint. With Gajim
  closed, **Back up OMEMO…** writes the whole database into a new `*.gajim-omemo.asc` file
  (`~/Documents` or a USB stick) encrypted by GnuPG with AES-256 and a passphrase you choose (pinentry
  asks); the file holds the private identity key, so the passphrase is its only protection.
  **Restore OMEMO…** decrypts it, checks that it is for this account and is a whole Gajim OMEMO database
  (SQLite integrity check, Gajim's schema version and tables, one valid identity) before writing anything,
  keeps the current database as `omemo_<address>.db.before-import-<time>`, and installs the copy with mode
  600. Restore on the next boot before Gajim connects the account, and back up again after each session.
  Contacts then see the same device and fingerprint and need not trust it again. Never use one backup
  on two computers at the same time (the sessions break), and a restored older backup may fail to decrypt
  messages until the sessions renew. If Gajim already connected with a new device, remove it with
  *Clear Devices* in Gajim's OMEMO trust settings. Command line:
  `prestium-gajim-keys --omemo-backup name@server FILE` and `--omemo-restore name@server FILE`.
- **Prestium Translate** (*Accessories* menu): offline English↔Russian translation and a rewriter that
  hides how you write. Nothing leaves the computer: the engine is Bergamot (the one in Firefox
  Translations) with Mozilla's English→Russian and Russian→English models on the image, run in
  bubblewrap with no network, no home folder and read-only models. **Translate** turns the text
  around as you pause (or on Ctrl+Enter); the direction button swaps languages, and *Detect from the
  text* picks it from Cyrillic. **Rewrite** has two strengths: **Light** removes invisible characters,
  look-alike letters from the other alphabet, emoji and emoticons, filler words, slang and
  British spellings, and evens out punctuation, quotes, dashes, capitals and contractions (some
  choices are random each time); **Strong** does that, translates the text to the other language and
  back, and cleans it again, so the wording changes too. *Show changes* marks what was removed and
  added. *Check before sending* lists what a rewrite can't hide (names, places, times, dates, numbers,
  addresses, rare words you repeat). **Paste & go** (Ctrl+Shift+V) pastes and runs; **Copy & clear**
  (Ctrl+Shift+C) copies the result and empties both boxes; the clipboard can be cleared after 60
  seconds. No history and no temporary files: only the mode, direction, strength and two switches
  are saved, and the boxes are emptied on Clear and on close. Rewriting lowers the chance that your
  style is matched to you, but can't promise it; what you say can identify you more than how you say
  it. `prestium-translate --translate en-ru|ru-en|auto` and `--rewrite light|strong` read stdin and
  print the result. The engine needs a processor with SSE4.1 (Intel from 2008, AMD from 2011); about
  0.5 seconds for a long paragraph on a recent processor, and about 300 MB of memory with both
  models loaded.
- **IRC over I2P and over Tor:** two separate The Lounge instances in the local-only Firefox, each
  signed in automatically. *IRC (I2P)* has IRC2P and Ilita. *IRC (Tor)* reaches IRC only through Tor's
  SOCKS port (the firewall allows its user nothing else, not even DNS), with onion presets and its own
  Tor circuits per network: OFTC (default), Ergo, DarkScience and IRCNow, none of which needs an
  account. Networks connect only when you choose Connect. A network you add yourself checks the
  server's TLS certificate by default; only the OFTC preset doesn't (its onion address authenticates
  it). Both instances use the Tech Innovation theme by default (10 bundled themes) and can't rewrite
  their own code or configuration.
- **Verified live image:** the root filesystem is mounted through dm-verity, and Prestium refuses to
  boot when it doesn't match the root hash in the boot menu (the kernel, initramfs and boot menu
  themselves are not covered yet; see the CHANGELOG's Known security limits).
- **UEFI Secure Boot:** boots with Secure Boot on, through Debian's signed boot chain:
  Debian's shim (signed by Microsoft), Debian's signed GRUB and Debian's signed kernel. The kernel
  command line includes `lockdown=confidentiality`, so the kernel is locked down even with Secure Boot off
  or on BIOS. The build stops if any of the signed boot files isn't Debian's signed file. The
  initramfs and the boot menus (and so the kernel command line) are not signed, as on Debian live images; a signed
  unified kernel image is future work. Booting with Secure Boot off, or on BIOS, works as before, and
  Prestium tells you when Secure Boot is off.
- **Fail-closed safety alerts** when the USB watchdog, MAC guard, Wayland broker, ptrace protection,
  AppArmor (module, service or any Prestium profile not in enforce mode), kernel lockdown, the boot
  settings check or the shutdown memory wipe isn't working, and when the time sync refuses a time.
  Prestium also says when it runs in a virtual machine (and, after 10 minutes, why Tor or I2P hasn't
  connected there) and when the image is more than 45 days old.
- **Session wipe at shutdown:** the session's files on the live overlay and the runtime secrets under
  `/run` (bridge lines, Tor's control cookie, IRC sign-in tokens and more) are deleted and checked; a
  failure is logged as "session wipe FAILED", never as success.
- **Network Logs, only when you ask:** in the default boot Tor and i2pd keep no logs. The boot menu
  entry *Prestium 2.1.2 (Network Logs)* (*Prestium 2.1.1 (Network Logs)* on the 2.1.1 ISO) turns on their logs and *Network > Network Logs*, a read-only
  view of the Tor, I2P and control-port filter logs of that boot.
- **Apps:** besides the above, OnionShare, KeePassXC, Kleopatra, LibreOffice, Evince (Document Viewer,
  the default for PDF, PostScript, DjVu, XPS and comic books), Audacity, VLC, Loupe, Metadata Cleaner, Feather (Monero, on I2P) and *Unlock Encrypted Volume* for LUKS, VeraCrypt,
  TrueCrypt and BitLocker volumes and file containers, without root. *(2.1.2)* Drives, volumes and
  images mount only with FAT, exFAT, NTFS, ext2/3/4, ISO 9660 or UDF filesystems; Btrfs, XFS and other
  types are refused (their kernel code is a large attack surface for a crafted image).
- **Only its own boot settings:** Prestium refuses to start, and restarts the computer, when the
  kernel command line isn't exactly the one in its boot menu. The initramfs checks first, then a
  service runs before AppArmor loads. GRUB loads only this stick's own boot files.
- **Hardware:** current firmware, PipeWire audio, HiDPI scaling, laptop keys, touchpad settings and an
  on-screen keyboard. (On `quick_qubes`, virtual hardware only, with no firmware; see
  [quick_qubes](#quick_qubes-prestium-in-a-vm-or-qubes-os).)

## quick_qubes: Prestium in a VM or Qubes OS

The `quick_qubes` branch builds Prestium (this tree: 2.1.2, not released; the published ISO: 2.1.1) for running **as a guest** in a virtual machine
(KVM/QEMU with virt-manager, GNOME Boxes or Proxmox; VirtualBox; VMware) or as a **Qubes OS**
standalone HVM qube that boots the ISO. The hypervisor owns the real hardware, so the image leaves out
what only real hardware needs. It is smaller and quicker to build, and it boots a little faster from a
virtual CD drive. Every security layer stays the same: firewall, AppArmor, sandboxes, Tor/I2P isolation,
dm-verity, kernel lockdown and the boot command line guard.

**A VM is not more private than a USB stick.** The host, and in Qubes OS dom0, can see everything
you type and everything on the screen. Run this build only on a host you trust. Its advantage is
convenience, plus Qubes OS's isolation from your other qubes. It does not hide you from the machine
it runs on.

### What is different from `main`

Removed (a VM never touches the hardware these drive):
- **All bare-metal firmware and CPU microcode:** the `prestium-firmware` package list (`firmware-*`,
  `amd64-microcode`, `intel-microcode`, `iucode-tool`, `atmel-firmware`, `wireless-regdb`), the
  trixie-backports firmware pin, `firmware-sof-signed`, the extra firmware in `optional-packages.txt`,
  the firmware licence preseeds and the `non-free-firmware` archive area. The host loads microcode for
  the real CPU, and the virtual devices need no firmware. live-build's `--firmware-chroot` and
  `--firmware-binary` stay explicitly `false`, and the new hook 9980 stops the build if a firmware or
  microcode package gets installed anyway. Don't boot this image on real hardware: it would run without
  the CPU's microcode security fixes. The boot menu says "VM only", and started outside a VM it shows a
  *Protection NOT active* warning for the whole session (`prestium-bare-metal.service`, security review
  F-08). Use the standard ISO from `main` on a computer.
- **Wi-Fi** (`wpasupplicant`, `wireless-tools`). A VM gets a virtual Ethernet card, and the host
  handles Wi-Fi.
- **Mobile broadband and phone tethering** (`modemmanager`, `ppp`, `usb-modeswitch`,
  `usb-modeswitch-data`, `usbmuxd`), along with their units and D-Bus aliases.
- **Graphics tablets** (`xserver-xorg-input-wacom`, `libwacom-bin`), and the **X drivers for real GPUs**
  (`xserver-xorg-video-all`, `-amdgpu`, `-ati`, `-intel`, `-nouveau`, `-radeon`). Kept: `-qxl`,
  `-vmware`, `-fbdev`, `-vesa` and the built-in modesetting driver, which cover virtio-gpu,
  bochs/stdvga (Qubes), QXL, VMware SVGA and VirtualBox VMSVGA. GPU passthrough to this image is not
  supported, because it has no GPU firmware.
- **`xinput`**, and the **Brightness** and **Touchpad** entries in the System menu, since a VM has no
  backlight and no touchpad. The tools stay installed but hidden, and the brightness keys already
  handle "no backlight".

Changed:
- **Name:** `Prestium-2.1.1-quick_qubes-amd64.iso` (a 2.1.2 build from this tree:
  `Prestium-2.1.2-quick_qubes-amd64.iso`). The boot menus say "Prestium VERSION quick_qubes", and
  os-release has `VARIANT_ID=quick_qubes`. Only the labels changed: the kernel command line is the same
  as on `main`, so the boot command line guard and its policy are unchanged.
- **The "running in a virtual machine" notice is information, not a warning.** On this build the VM is
  the expected environment. The notice still says what the host can see. The 10-minute "why Tor or
  I2P hasn't connected" diagnosis is kept and now knows Xen/Qubes OS. It explains the static address
  a Qubes HVM needs, the Qubes clock (dom0), and why I2P fails behind a sys-whonix or VPN net qube.
- **Qubes OS network cards keep their address.** Spoofing a Xen paravirtual card's MAC address (every
  network card of a Qubes HVM) cuts the network: the net qube pins the address Qubes assigned, and in
  Qubes that address never leaves the computer anyway. The outside world sees sys-net's card. For those
  cards only, and only when the address is in Qubes OS's range (`00:16:3e:5e:6c:xx`, the default
  `qvm-prefs mac`), the MAC spoofing script and the MAC guard keep the host's address. A Xen card with
  another address (XCP-ng or another Xen host, where a bridged network shows the address on your LAN) is
  spoofed like any card (security review F-09); if that host then drops the traffic, or a qube has a
  custom `mac`, boot *MAC address spoofing off*. *(2.1.2)* The exception rests on the address alone:
  from inside an HVM, Prestium can't tell Qubes OS from another Xen host without Qubes' own tools (the
  hypervisor, DMI strings and xenbus look the same), so a non-Qubes Xen host whose card has an address
  in `00:16:3e:5e:6c:xx` (an admin's choice, or by chance: 1 in 65536 of Xen's random `00:16:3e`
  addresses) also keeps its address, and that host's LAN may see it. On such a host, give the card
  another address. Emulated cards
  (e1000, rtl8139, virtio-net, vmxnet3) in KVM, VirtualBox and VMware are still spoofed. With a bridged
  VM network, the VM's MAC address does reach your LAN.
- **A faster boot from a virtual CD:** live-boot hides SATA/IDE disks and normally waits 8 seconds for
  a USB medium before it loads the optical drivers. In a VM (the CPU's hypervisor flag) it waits
  1 second.

Kept on purpose:
- **No guest agents** (`qemu-guest-agent`, `spice-vdagent`, VirtualBox Guest Additions, VMware Tools
  or open-vm-tools, Qubes tools). They are channels between host and guest (shared clipboard, file
  transfer, commands run in the guest, window and screen integration), and each one is code that both
  sides talk to. Without them, nothing is shared with the host except the virtual screen, keyboard,
  mouse and network. That also means no shared clipboard, no automatic window resizing and no
  host-to-guest file drag and drop. Don't install them.
- **MAC spoofing and the MAC guard** on emulated cards (see above). They do no harm in a VM, and they
  matter with bridged networking.
- **The boot-medium watchdog:** it arms on the virtual CD drive, so ejecting or detaching the ISO from
  the host powers the VM off, like pulling the USB stick. Booted with `toram`, it stays off as before.
- **Secure Boot through shim, GRUB and the kernel:** it works in UEFI VMs with Secure Boot keys (OVMF
  `*.ms.fd`, VMware, VirtualBox 7). It doesn't matter in Qubes OS, whose HVMs boot SeaBIOS (isolinux),
  but it does no harm. `lockdown=confidentiality` holds either way.
- **The internal-disk blacklist** (`ahci`, `libata`, `nvme` and the patched live-boot fallback), the
  full kernel command line and its guard, dm-verity, AppArmor, bubblewrap, Landlock, the ferm firewall,
  time over Tor, the shutdown memory wipe, the camera/microphone-off entry, PipeWire audio, `pcscd` (for
  passed-through smartcards) and the on-screen keyboard (accessibility).

### Running it in a VM (KVM/QEMU, VirtualBox, VMware)

- **Memory and CPUs:** 4 GB of RAM (3 GB at least; the live system and its overlay live in RAM) and
  2 or more vCPUs. No virtual disk is needed: Prestium never installs and doesn't use one.
- **Boot media:** attach the ISO as the VM's CD/DVD drive. BIOS or UEFI both work, and so does UEFI
  with Secure Boot.
- **Network:** a NAT network (virt-manager's `default`, VirtualBox "NAT Network") or a bridge. User-mode
  networking (QEMU `-nic user`/SLIRP, plain VirtualBox "NAT") works for Tor, but I2P barely works
  behind it. The VM diagnosis tells you if that is the problem.
- **Clock:** the VM's hardware clock must be UTC (virt-manager: `<clock offset='utc'>`; VirtualBox:
  System > Motherboard > "Hardware Clock in UTC Time"). Tor and I2P refuse a wrong clock.
- **Graphics:** virtio (without 3D), QXL, VMSVGA or VMware SVGA.
- **No guest additions or tools** (see above). In virt-manager you can also remove the "qemu-ga" and
  "spice" channel devices, which have nothing to talk to.

Example (libvirt, NAT network, no disk):

    virt-install --name prestium --memory 4096 --vcpus 2 --osinfo linux2022 \
        --cdrom Prestium-2.1.1-quick_qubes-amd64.iso --disk none --livecd \
        --network network=default --graphics spice --video virtio

### Running it in Qubes OS

Prestium runs as a **standalone HVM** that boots the ISO each time, as a live system. It has no
Qubes tools, so it gets no seamless windows, no inter-qube clipboard or file copy, and no qrexec. It
shows up as one window with its own desktop.

1. **Create the qube** (dom0). In the Qube Manager: *New qube*, *Standalone* tab, "install system from
   device" (this sets HVM mode), net qube **sys-firewall**. Or on the command line:

       qvm-create --class StandaloneVM --label red --property virt_mode=hvm \
           --property kernel='' --property memory=4096 --property maxmem=0 prestium
       qvm-prefs prestium netvm sys-firewall

   `kernel=''` lets the qube boot the ISO's own kernel. `maxmem=0` turns memory balancing off (it needs
   Qubes tools). Give it at least 3 GB. The qube's disk volumes stay empty and unused.
2. **Boot the ISO**, kept in another qube (never copy it to dom0):

       qvm-start prestium --cdrom=<qube-with-the-iso>:/home/user/Prestium-2.1.1-quick_qubes-amd64.iso

   Do this on every start: it is a live system, and nothing is kept between boots. In the Qube Manager,
   use "Boot qube from CD-ROM" in the qube's settings.
3. **Set the network address by hand.** Qubes gives every qube a fixed IP address, but no DHCP reaches
   an HVM that uses Xen's network drivers, which Debian's kernel has. Look up the qube's IP address and
   gateway in its Settings (Basic tab) or with `qvm-ls -n` in dom0. Then, in Prestium, open the network
   icon's menu > *Edit Connections* > the wired connection > *IPv4*: method **Manual**, the qube's
   address with netmask `255.255.255.0` (or `255.0.0.0`) and the gateway shown. **Leave DNS empty:**
   Prestium has no system DNS, because Tor and I2P do their own lookups. The VM diagnosis repeats these
   steps if it finds no route after 10 minutes. The setting is gone at the next boot, like everything
   else.
4. **Clock:** a Qubes HVM's clock comes from dom0 (the clock qube in Qubes Global Settings). If Tor
   complains about the clock, fix dom0's clock.

**Net qube: sys-firewall, not sys-whonix.** Prestium runs its own Tor (and I2P). With sys-whonix as
its net qube, Prestium's Tor runs inside Whonix's Tor ("Tor over Tor"). That is slower, gives no extra
anonymity, and may make your traffic stand out. Whonix also sends every TCP connection through Tor and
drops UDP, so I2P can't work. A VPN qube as net qube is possible, with the usual caveat that the VPN
sees that you use Tor and I2P.

Other notes:
- No sound without Qubes tools.
- Qubes OS hides the real hardware and its MAC address from Prestium anyway (sys-net owns the network
  card). This is why the Xen card keeps its address (see above).
- The boot-medium watchdog arms on the attached CD. Shutting the qube down from Prestium's menu is the
  normal way out, and the shutdown memory wipe runs as on real hardware.

## Known limits

- **Someone who can write to the USB stick can change the next boot.** dm-verity checks the root
  filesystem and the boot menu is password-locked, but both checks live in unsigned files on the stick:
  the boot menus (`grub.cfg`, with the root hash and the password hash), the initramfs and live-boot in
  it, and the initramfs check that refuses any kernel command line other than the image's own. Secure
  Boot covers only shim, GRUB and the kernel (Debian's signed files); GRUB doesn't check the initramfs.
  Replacing those files together with the image defeats both checks. The future fix is a signed unified kernel image (UKI: kernel, initramfs and
  command line in one Secure Boot-signed file); it isn't implemented. Keep the stick with you, and
  check it against a signed release from another computer (see Verify a download).
- **X11-only programs share one Xwayland server**, so they can see each other's input and windows
  (not those of Wayland apps such as the browsers).
- **Per-app folders limit writes, not reads:** a compromised viewer can still read the file folders
  (it has no network to send them anywhere).
- **A kernel memory-corruption bug can still be turned into an escape through the vDSO.** The
  technique in Phrack 73 ([Escaping from a Docker container through vDSO](https://phrack.org/issues/73/escaping-from-a-docker-container-through-vdso_md.html))
  moves or remaps the vDSO (`mremap()`, or `arch_prctl()` with checkpoint/restore support) so that even a
  weak primitive such as an arbitrary increment can rewrite code every process runs, which escapes
  AppArmor, bubblewrap and Landlock alike. The fix, `CONFIG_MSEAL_SYSTEM_MAPPINGS` (system mappings
  sealed with `mseal`), needs kernel 6.15 or later; Debian 13's 6.12 doesn't have it. `vsyscall=none`
  and `ia32_emulation=0` remove the legacy mappings and the 32-bit entry points, not this one.
- **Confined applications don't save GSettings changes or see the system bus.** dconf writes would let
  any application change every other application's settings, so they stay blocked; KeePassXC can't see
  the screen lock (use its idle timeout); GTK 3 applications (Claws Mail, Evince, LibreOffice, Audacity)
  keep their own file dialogs, limited to the folders their profiles allow.
- The ISO itself isn't signed (`SHA256SUMS` is), and builds are not yet bit-for-bit reproducible.
- More, with details, in the CHANGELOG's Known security limits.

## Tor Connection Assistant: DNS design

**DNS design.** Prestium has no system DNS on purpose, which is why Snowflake and WebTunnel did not
work in earlier releases: they need to look up host names (Snowflake's front domains and STUN servers, meek's
front, the WebTunnel bridge's host). Since 2.0:

- **Tor traffic is not routed through I2P.** Tor and its pluggable transports connect directly.
- Only those **host-name look-ups** go through I2P: the helper asks several DNS-over-HTTPS providers
  **in parallel** (Cloudflare, Google, Quad9, AdGuard, Mullvad; port 443 only, keep-alive HTTPS
  connections) through i2pd's HTTP proxy (127.0.0.1:4444), which forwards them to the I2P outproxy
  (`proxy4uwdijqxac2bvdx4fuhem6njmiwukuk2gelejv2nzxka2xq.b32.i2p`). The first valid answer (public
  IPv4 only) wins, failing providers are dropped, and answers are cached.
- The answers are pinned in a marked block of `/etc/hosts`, which the transports (run by Tor as
  `debian-tor`) read; nothing else on the system resolves names. So a network that blocks or
  poisons DNS for Tor infrastructure cannot stop Snowflake or WebTunnel from finding their servers.
- The look-ups run as a dedicated user, `prestium-ptdns`, which the firewall lets reach
  127.0.0.1:4444 and nothing else.
- **Firewall stays strict**: Tor's uid may use TCP as before; **UDP is allowed for Tor's uid only
  while Snowflake mode is on** (WebRTC/STUN), never to loopback, via `/etc/ferm/prestium-tor-pt.conf`
  which the helper rewrites and ferm includes.
- **Snowflake under AppArmor:** Debian's `system_tor` profile blocked the transports from reading the
  system CA bundle, so Snowflake's TLS to its broker failed; `/etc/apparmor.d/local/system_tor`
  adds `abstractions/ssl_certs` and the network reads Snowflake's WebRTC stack needs.

## Verify a download

Check a download before you write it to a USB stick.

- **2.1** writes `SHA256SUMS` (the ISO, its manifest, its dm-verity root hash and its package list). When a release is signed
  (`SHA256SUMS.asc` from `scripts/sign-release.sh`): import the Prestium release key, compare its full
  fingerprint with the one published with the release, then

  ```
  gpg --verify SHA256SUMS.asc SHA256SUMS
  sha256sum --ignore-missing -c SHA256SUMS
  ```

  The first command must say "Good signature" from that fingerprint; a warning that the key is not
  certified is normal. The second must say `OK` for the ISO.
- **Release key** (security review F-11): a release is only verifiable once its signing key's full
  40-hex fingerprint is published here and on prestium.org, and `SHA256SUMS` and `SHA256SUMS.asc` are
  published next to the ISO or torrent. No fingerprint has been published for 2.1.1 yet, so the 2.1.1
  torrent can't be checked against a signature: the torrent's piece hashes only check that the data
  matches the torrent file in this repository, not who made it. Until a fingerprint is listed here, treat
  the torrent as unverified, or build the ISO yourself.

  Release key fingerprint: *not yet published*
- **2.0** has no signed checksum file. Compare `sha256sum Prestium-2.0-amd64.iso` with the SHA-256 on
  prestium.org. Its torrent is no longer in this repository. A torrent's piece hashes check the data as it downloads, but don't
  prove who made the image.

To build the same image yourself, see [BUILDING.md](BUILDING.md); each build writes a manifest of what
went into it.

## Repository layout

- `auto/`, `config/`, `build.sh`, `scripts/`, `thirdparty/`: the live-build configuration
  (see [BUILDING.md](BUILDING.md)); `thirdparty/` holds the pinned versions, hashes and publisher keys.
- `i2pseeds.su3`: the signed I2P reseed file the build falls back to (signature-checked) when checki2p.com has none.
- `Prestium-2.1.1-quick_qubes-amd64.iso.torrent`: the torrent for the 2.1.1 quick_qubes ISO, the current
  release (see Verify a download). There is no torrent for 2.1.2 yet.
- `tests/`: checks for the boot chain (dm-verity, boot menu lock, command line policy, Secure Boot),
  the firewall, sandboxes and AppArmor profiles, the Wayland broker and its dialogs, the MAC guard,
  the Tor and I2P helpers, The Lounge, the Browser Updater, Gajim OpenPGP Keys, Prestium Translate and the desktop's design; `tests/ci.sh`
  runs the ones that don't need a live session.

## License

MIT, see [LICENSE.txt](LICENSE.txt).
