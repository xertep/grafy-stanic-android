# Grafy stanic ČHMÚ

Samostatná Kivy aplikace pro Android podle desktopového `grafy_stanic_edited.pyw`.

## Funkce

- Individuální graf stanice s teplotou, přízemní teplotou, větrem, vlhkostí, slunečním svitem, směrem větru, srážkami, tlakem a sněhem.
- Porovnání stanic pro JM, VY a ZL a šest původně dostupných měření.
- Při srážkách se zahrnou i doplňkové srážkoměrné stanice a tabulka denních úhrnů Dnes/Včera.
- Výběr stanice/oblasti nepožaduje grafová data. Načítání spustí až `Zobrazit`.
- Dotyk grafu zobrazí nejbližší měření, gesto dvěma prsty přibližuje a tažení po přiblížení posouvá graf.
- Data se stahují souběžně s časovým limitem a pětiminutovou pamětí.

## Projekt a build

Projekt je nezávislý na aplikaci předpovědi. Pro APK je potřeba Linux (nebo WSL2) s Java 17 a Buildozer:

```sh
python -m pip install buildozer==1.5.0 setuptools cython==0.29.34
buildozer -v android debug
```

GitHub Actions workflow `.github/workflows/build-android.yml` sestaví debug APK a uloží APK a dostupný Buildozer log jako artefakt. Aplikace nepoužívá Pandas; stejné převody časů a výpočty pracují nad JSON řádky v Pythonu. To snižuje nativní závislosti Android buildu. Grafy používají Matplotlib Agg vykreslený do Kivy textury.

## Omezení ověření

V tomto Windows prostředí nebyl dostupný Linux build runtime. APK proto musí potvrdit Actions nebo Linux/WSL build a dotykové ovládání je nutné ověřit na zařízení. Workflow lze spustit po nahrání tohoto projektu do `xertep/grafy-stanic-android`.
