# Shining Force III Recomp — Scenarios 1–3 and Premium Disc

Play Sega Saturn’s **Shining Force III** on Windows, Linux and Apple Silicon Macs. The launcher turns the SH-2 code on your own supported disc into a native game build. Preparation runs locally with bundled tools. You only need a CUE with its BIN tracks or a CHD.

## French Scenario 1 test for [#32](https://github.com/mattkuhnQAAI/sfiii-native/issues/32)

**Windows test branch.** The v1.0.0 download alone does not include this fix. No compiler setup is needed. The submitted inventory matches, but the French game still needs a real play test.

1. Extract the [Windows v1.0.0 application](https://github.com/mattkuhnQAAI/sfiii-native/releases/download/v1.0.0/SFIII-Native-1.0.0-win64.zip) into a **new folder**. Leave your regular installation untouched.
2. Download and extract [this branch ZIP](https://github.com/mattkuhnQAAI/sfiii-native/archive/refs/heads/codex/issue-32-french-translation.zip). Copy the two files below into the new application folder, replacing only those files.

| From the branch | Destination relative to `SFIII Native.exe` |
|---|---|
| `tools/disc_profile.py` | `payload/app/tools/disc_profile.py` |
| `desktop/prepare.py` | `payload/app/desktop/prepare.py` |

3. Open **SFIII Native.exe**, choose **Scenario 1 → Use translated edition**, select your French CUE or CHD and choose a **new, empty game-data folder**. Click **Prepare game**, then **Play**.
4. Please report in [#32](https://github.com/mattkuhnQAAI/sfiii-native/issues/32) whether preparation finishes, the opening plays and the first French dialogue appears correctly. If testing English V25 too, use a different empty folder. For errors, share the exact message and any new `unregistered-disc.json` after checking for personal paths. Please keep disc images and saves private.

<details>
<summary>Instructions en français</summary>

Décompressez les deux archives ci-dessus dans des dossiers séparés. Dans la nouvelle copie de l’application Windows, remplacez uniquement les deux fichiers indiqués dans le tableau. Gardez votre installation habituelle intacte.

Ouvrez **SFIII Native.exe**, choisissez **Scenario 1 → Use translated edition**, sélectionnez votre CUE ou CHD français et choisissez un nouveau dossier de données vide. Cliquez sur **Prepare game**, puis sur **Play**. Merci de préciser dans le ticket #32 si la préparation aboutit, si l’introduction démarre et si les premiers dialogues en français s’affichent correctement. Pour tester aussi la version anglaise V25, utilisez un autre dossier vide. Ne publiez ni le jeu ni vos sauvegardes.

</details>

## What’s new in v1.0.0

- **Premium Disc** now has Japanese and translated editions in the launcher. Select the fourth card, choose your edition and prepare it in a separate folder.
- **Battle graphics** improve animated water, reduce dotted terrain edges with filtering on or off, and keep widescreen active through more battle camera changes.
- **Disc recognition** fixes the root boot-file lookup for all three sets of Translation Project v25.1 add-ons reported in [#29](https://github.com/mattkuhnQAAI/sfiii-native/issues/29). The submitted inventories pass identification. Gameplay on those exact discs remains unverified.
- **Preparation and recovery** improve startup checks and recovery after an interrupted installation. Release packaging checks the source revision and runtime patch before building.

### Display options

- **Widescreen battles** keep terrain visible through fog when you target a spell or cancel an attack. The renderer extends nearby floor and wall textures into small gaps at the edges of 16:10 and 16:9 views.
- **Cleaner terrain** reduces black seams and dotted outlines on animated ground as the camera rotates. Floor and wall filtering keeps character sprites and menus sharp.
- **CRT filters** add Soft, Strong and PVM presets under **Graphics → CRT filter**. Switch to Off for the original presentation.

## Downloads

[Windows application ZIP](https://github.com/mattkuhnQAAI/sfiii-native/releases/download/v1.0.0/SFIII-Native-1.0.0-win64.zip) · [Linux archive](https://github.com/mattkuhnQAAI/sfiii-native/releases/download/v1.0.0/SFIII-Native-1.0.0-linux-x86_64.tar.gz) · [Apple Silicon app archive](https://github.com/mattkuhnQAAI/sfiii-native/releases/download/v1.0.0/SFIII-Native-1.0.0-darwin-aarch64.tar.gz)

[Release notes and checksums](https://github.com/mattkuhnQAAI/sfiii-native/releases/tag/v1.0.0) · [All releases](https://github.com/mattkuhnQAAI/sfiii-native/releases) · [Windows setup](docs/DESKTOP.md) · [Linux and macOS setup](docs/POSIX.md)

## Playing and updating

1. Extract the entire archive and open **SFIII Native**.
2. Choose your scenario, disc image and a writable game-data folder for that edition.
3. Select **Prepare game**. Once preparation finishes, select **Play**.

**Updating from an older build?** Use an ordinary in-game save, select the same disc and game-data folder, then prepare again. Quick states and replay checkpoints depend on the original build and disc. Keep that build if you still need them.

![Experimental original-graphics widescreen](https://github.com/mattkuhnQAAI/sfiii-native/releases/download/v0.4.0-preview1/screenshot-scenario2-widescreen-5x.png)

## Highlights

- **Graphics** — Render at up to 9×, with optional 4× supersampling, vertex precision and five scaling filters. Try 5× with 16:10 and original graphics first. The other aspect options are 4:3 and 16:9.
- **Controllers** — Set up and test a PlayStation, Xbox, Saturn USB or generic controller.
- **Game saves** — Import and export BIN and YSBAK files in the Windows Save Manager. Internal and cartridge memory are stored separately. Compatible Saroo editors can use exported ordinary saves.
- **Shortcuts** — F5 saves a state, F9 restores it, F6 cycles speed, F8 captures an issue, F10 hides the toolbar and F11 toggles fullscreen.

[Controls and settings](docs/USAGE.md) · [Build from source](docs/BUILDING.md)

## Registered game editions

The launcher recognizes selected original and translated discs across all three scenarios. It checks disc contents, so different patches with the same version label can produce different results. The three add-on variants reuse existing profiles when the boot program size matches a known layout. The Premium Disc has separate profiles for the Japanese and translated releases.

<details>
<summary>View the 15 registered profiles and testing history</summary>

| Game and registered edition | Windows evidence |
| --- | --- |
| Scenario 1 — USA MK-81383 V1.001, unpatched | v0.9.1 title and fresh-intro routes; older town/battle/transition checks. Full campaign unvalidated. |
| Scenario 1 — Translation Project v25.1 | v0.9.1 intro, original-save load and fresh-opening routes. Broader gameplay unvalidated. |
| Scenario 2 — Translation Project v24 | v0.9.1 isolated producer checks for its BOOT family. Towns, battles, items/spells and snapshots were exercised on earlier builds; no complete campaign claim. |
| Scenario 2 — v25.1 migrated from the registered v24 image | Experimental exact locally migrated image. v0.9.1 producer-family checks; limited intro/save/transition evidence on earlier builds. This does not establish every v25.1 variant or original-Saturn compatibility. |
| Scenario 2 — supplied V1.003 image, header reports V24 | Exact translation version unverified. Eight v0.9.1 routes include title, town/house, player saves, camera/battlefield and native-state continuations. Local high-resolution performance/audio comparisons also use this image. |
| Scenario 3 — Translation Project v25.1 | v0.9.1 title, recorded dream and fresh ship-introduction routes. Earlier first-battle/priest-interior evidence; broader battles and campaign transfers unvalidated. |
| Scenario 3 — Translation Project v25.1, newly patched source variant | Experimental exact profile. Locally compiled and reached a recorded harbor transition; battle and intro comparisons against the earlier image have differences requiring further investigation. Other patch selections may have different identities. |
| Scenario 2 — Translation Project v25.1 on V1.003 | Experimental exact profile from contributor PR #16. Contributor reports Linux audit/build/boot; this exact disc is unavailable in the maintainer suite. |
| Scenario 2 — Translation Project v25.1 on V2.000 | Experimental exact profile from contributor PR #16, separate from the locally migrated image above. Local gameplay validation unavailable. |
| Scenario 3 — original Japanese GS-9203 V1.001 | Experimental. Local compilation and opening-route checks passed. Full campaign and save transfers remain unvalidated. |
| Scenario 3 — Translation Project v25.1, Redump base | Experimental exact profile from contributor PR #16, separate from the previously supplied image. Local gameplay validation unavailable. |
| V25.1 + V25+ default add-ons — Scenario 1 USA, Scenario 2 V1.003/V2.000, Scenario 3 Redump | Four experimental exact profiles from contributor PR #19. Other add-on combinations must pass the layout checks. Maintainer disc/gameplay fixtures unavailable. |
| Premium Disc — Japanese and translated | Experimental. Menu and battle coverage is limited. |
| Other revisions | Exact matches or reviewed compatible layouts only. |

### Fan translations

Choose the edition your patch was built from and use a separate game-data folder. The launcher can recognize new dialogue and artwork on selected layouts across Scenarios 1–3 and both Premium Disc editions. It checks the boot header, file list and program fingerprints, then builds and checks startup locally. Changing an overlay, adding a file or replacing the boot program may require a new compatibility review.

The V24-header Scenario 1 inventory in [#32](https://github.com/mattkuhnQAAI/sfiii-native/issues/32) has an experimental mapping. Identification has been checked against the submitted report. Compilation and gameplay on the French disc still need testing.

Windows can test compatible program mappings in an isolated folder. Unknown revisions produce a local `unregistered-disc.json` report.

</details>

## Optional local AI artwork

[Separate builder ZIP](https://github.com/mattkuhnQAAI/sfiii-native/releases/download/builder-v0.9.3/SFIII-Offline-Graphics-Builder-0.9.3-Windows-x64.zip) · [Setup and supported artwork](docs/DESKTOP.md#optional-graphics-builder)

The experimental Windows builder uses your Vulkan GPU to create Animated, Illustrated or General artwork from your own disc. Use **Attach packs to game** to connect the finished pack to its matching edition. Use original artwork in widescreen because replacements can misalign.

<details>
<summary>Compare artwork styles, title screens and rendering resolutions</summary>

[![Airo village: Original, Animated, Illustrated and General](https://github.com/mattkuhnQAAI/sfiii-native/releases/download/v0.6.0-preview1/airo-ai-options.png)](https://github.com/mattkuhnQAAI/sfiii-native/releases/download/v0.6.0-preview1/airo-ai-options.png)

[![Battle formation: Original, Animated, Illustrated and General](https://github.com/mattkuhnQAAI/sfiii-native/releases/download/v0.6.0-preview1/battle-ai-options.png)](https://github.com/mattkuhnQAAI/sfiii-native/releases/download/v0.6.0-preview1/battle-ai-options.png)

| Scenario 1 USA title | Scenario 2 translated title |
| --- | --- |
| ![Scenario 1](https://github.com/mattkuhnQAAI/sfiii-native/releases/download/v0.4.0-preview1/screenshot-scenario1-title.png) | ![Scenario 2](https://github.com/mattkuhnQAAI/sfiii-native/releases/download/v0.4.0-preview1/screenshot-scenario2-v24-title.png) |

| 2× rendering | 5× rendering |
| --- | --- |
| ![2x](https://github.com/mattkuhnQAAI/sfiii-native/releases/download/v0.4.0-preview1/screenshot-scenario2-2x.png) | ![5x](https://github.com/mattkuhnQAAI/sfiii-native/releases/download/v0.4.0-preview1/screenshot-scenario2-5x.png) |

</details>

## Status and validation

This experimental static recompilation uses a runtime for Saturn graphics, audio and storage. The Windows renderer passed 52 frame comparisons across all three scenarios on Vulkan and Direct3D 12, including 16:10 and 16:9 views. Ten recorded Scenario 3 routes cover one battle scene, including camera movement, targeting and cancellation. Full campaigns, every disc revision and hardware fidelity remain open areas for testing.

Widescreen can still reveal missing objects or repeated textures where the game stops drawing. Linux and Apple Silicon packages have synthetic test coverage. The macOS app is ad-hoc signed.

## Upcoming features

Current priorities include wider battle and spell coverage, more reliable save transfers, additional disc profiles and further work on widescreen visibility.

## Support development

If you'd like to support development and testing, you can [leave a tip via PayPal](https://paypal.me/mattkuhn14). Contributions are optional and the project remains free and supplies no game data.

## Credits and licensing

Built on [saturn-recomp](https://github.com/callumjenkins/saturn-recomp), derived from [saturnkit](https://github.com/vs-sr-dev/saturnkit). SFIII format/module research uses [SF3Tools](https://github.com/Synival/sf3tools). Controller mappings use [SDL_GameControllerDB](https://github.com/mdqinc/SDL_GameControllerDB); rendering and input use [SDL3](https://github.com/libsdl-org/SDL).

Project source is [MIT licensed](LICENSE); third-party code retains its notices. See [THIRD_PARTY.md](THIRD_PARTY.md). Shining Force III and Sega Saturn belong to their respective rights holders. This unofficial project grants no permission to redistribute game content.
