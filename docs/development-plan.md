# Fejlesztés és ellenőrzés

A forrás szerkezete a névjegymodellt, a fájlformátumokat és a meghajtóműveleteket külön modulokban tartja. A Qt Widgets felület egy háttérszálon végzi a képfájlok dekódolását és másolását, valamint az importálást és exportálást. A galéria a látható képek körüli előnézeteket tartja memóriában.

A munkafolyamat ellenőrzéséhez futtasd a unittest teszteket, készíts képernyőképeket a szimulált meghajtóval, majd indítsd el a PyInstaller-csomagot. Kiadás előtt ellenőrizd a kézi és automatikus felismerést, a leválasztást, a VCF-importot és a fájlműveleteket valódi TA-1543 készülékkel, valamint a futást a legrégebbi célrendszereken.
