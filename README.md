<img src="resources/icons/phone.svg" alt="Nokia110 Explorer ikon" width="64" height="64">

# Nokia110 Explorer v0.1.0

Magyar nyelvű, offline névjegy- és fényképkezelő a Nokia 110 4G (2023, TA-1543) készülékhez. Független segédprogram. Telefon nélkül is szerkeszthető és menthető a helyi névjegylista.

**Windows x86-64 · Linux x86-64** · [GPLv3](LICENSE) · [![Build and release](https://github.com/baloghim/Nokia110_Explorer/actions/workflows/build.yml/badge.svg?branch=main)](https://github.com/baloghim/Nokia110_Explorer/actions/workflows/build.yml)

## Letöltés

- [**Windows x86-64 – Nokia110Explorer.exe**](https://github.com/baloghim/Nokia110_Explorer/releases/latest/download/Nokia110Explorer.exe)
- [**Linux x86-64 – Nokia110Explorer-linux-x86_64.tar.gz**](https://github.com/baloghim/Nokia110_Explorer/releases/latest/download/Nokia110Explorer-linux-x86_64.tar.gz)
- [SHA256SUMS.txt](https://github.com/baloghim/Nokia110_Explorer/releases/latest/download/SHA256SUMS.txt) · [Összes kiadás](https://github.com/baloghim/Nokia110_Explorer/releases)

Windowson futtasd az EXE-t. Linuxon bontsd ki az archívumot, majd indítsd el a `Nokia110Explorer/Nokia110Explorer` fájlt. A Linux kiadási csomag célja glibc 2.35 vagy újabb. A rendszerfüggőségek és a forrásból futtatás lépései alább találhatók.

## Telepítés és indítás

A fejlesztési alap Python 3.9 vagy újabb, x86-64 és Qt Widgets 5.15. Windows 10 1607+, Debian 11+ és Linux Mint kompatibilitási célok. A fejlesztői ellenőrzés Debian 13-on, Python 3.12-vel történt. Linuxon a grafikus futtatáshoz a Qt XCB rendszerkönyvtárai szükségesek, többek között a `libxcb-xinerama0` és az `libxkbcommon-x11-0`, ha hiányoznak. Debianon a virtuális környezethez a `python3-venv` rendszer-csomag szükséges.

Linux:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python main.py
```

Windows PowerShell:

```powershell
py -3.9 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

A telepítés után az alkalmazás futása nem igényel hálózatot, külön USB-illesztőprogramot, adatbázist vagy rendszergazdai jogosultságot.

## Telefon csatlakoztatása

1. Csatlakoztasd a telefont adatátvitelre alkalmas microUSB-kábellel, majd a telefonon válaszd az **U lemez** módot.
2. Ha a kötet felismerhető, az alkalmazás magától csatlakozik. Más esetben a **Telefon → Meghajtó kiválasztása** menüben válaszd ki a kötet gyökerét.
3. A **Frissítés** újraolvassa az exportokat és a képfájlok listáját. A Fotók törléséhez kézi meghajtóválasztás szükséges.

## Névjegyek

Telefonról olvasáshoz először a készülék saját **Importálás/Exportálás** menüjében készíts exportot. A **Telefonexport** gomb a dátumozott VCF-pillanatképeket listázza, a legújabbat elsőként. A forrás és a mentetlen módosítások a névjegytáblázat fölött láthatók. Kereshetsz, rendezhetsz, Ctrl vagy Shift segítségével több sort jelölhetsz ki, és név vagy telefonszám alapján kereshetsz lehetséges duplikációkat.

A **Mentés** a szerkeszthető helyi JSON-listát menti. Importálható a Nokia vCard 2.1, a vCard 3.0, a CSV, az XLSX és a JSON. Exportáláskor ugyanezek, valamint TXT és HTML választható. A CSV és az XLSX importnál ellenőrizd az oszlopok hozzárendelését és a fejlécet. XLSX esetén munkalapot is választhatsz. A számmá alakított táblázatcellák elveszett kezdő nullái nem állíthatók helyre. Az exportált CSV pontosvesszős és UTF-8 BOM-os. A képletként értelmezhető cellák aposztrófos szövegjelölést kapnak. Saját CSV visszaolvasásakor a jelölés eltávolítása az importablakban választható.

Telefonra másoláskor új `N110_IMPORT_*.vcf` készül. Válaszd le biztonságosan az USB-meghajtót, húzd ki a kábelt, majd a telefon **Importálás/Exportálás** menüjében importáld a fájlt. A telefon hozzáfűzi a rekordokat és ismételt importáláskor duplikálhat. Teljes csere előtt készíts friss exportot, ellenőrizd a program által létrehozott helyi biztonsági másolatot, és csak utána töröld tömegesen a telefon régi rekordjait. A VCF exporton kívüli adatok, például a csoportok, ikonok és egyéni csengőhangok elveszhetnek cserekor.

## Fényképek

A **Fényképek** fül a 320 × 240 képpontos képeket eredeti méretben mutatja. A nagyobb képek előnézete aránytartóan kisebb. Kijelölt vagy összes képet menthetsz, átkódolás nélkül. Névütközéskor a letöltés új fájlnevet kap. A kézi meghajtóválasztás után törölhetsz a galériából. Letöltés utáni törléshez külön jelölőnégyzet és megerősítés kell, és csak az ellenőrzött másolás után indulhat a törlés.

## Tesztek és csomagolás

```sh
.venv/bin/python -m unittest discover -s tests -v
PYTHONPATH=. QT_QPA_PLATFORM=offscreen .venv/bin/python scripts/capture_screenshots.py
.venv/bin/python -m pip install -r requirements-build.txt
./scripts/build_linux.sh
```

Windowson a `requirements-build.txt` telepítése után futtasd a `scripts/build_windows.ps1` szkriptet. A Windows build egyetlen saját ikonos `dist/Nokia110Explorer.exe` fájl. Linuxon a `dist/Nokia110Explorer` teljes könyvtára hordozható. A csomagolt alkalmazáshoz külön Python nem szükséges. A Linux csomagot a megcélzott legrégebbi Linux rendszeren kell elkészíteni, mivel a glibc visszafelé nem kompatibilis. A Debian 13 csomag nem igazolja a Debian 11 futást.

## Képernyőképek

![Névjegykezelő mesterséges adatokkal](docs/screenshots/nevjegyek.png)

![Névjegyszerkesztő](docs/screenshots/nevjegyszerkeszto.png)

![Fényképgaléria](docs/screenshots/fenykepek.png)

## Ismert korlátozások

- A fizikai USB-csatlakozást, a telefonon végzett importot és a Windows-csomagot még valódi eszközön kell ellenőrizni.
- A felismerés a QStorageInfo kötetlistáját, a Nokia kötetnevet és Linuxon, ahol elérhető, a sysfs USB-azonosítókat használja. Kézi könyvtárválasztással szimulált adathordozó is kipróbálható.
- A névjegymodell egy nevet, egy mobil- és egy otthoni számot tárol. A további vCard-mezőket az import figyelmeztetéssel hagyja ki.

## Licencek

A projekt és a saját, ehhez a projekthez rajzolt helyi SVG/ICO ikonok licence GPL-3.0-only. Külső ikonkészlet nincs. PyQt5 GPL v3, Qt LGPL v3, openpyxl és et-xmlfile MIT. A PyInstaller GPL v2, csomagolási kivétellel.
