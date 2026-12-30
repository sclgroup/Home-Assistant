# Midea outdoor temperature sensors

[Magyar útmutató](#magyar-útmutató) · [PR #199235](https://github.com/home-assistant/core/pull/199235) · [Issue #197443](https://github.com/home-assistant/core/issues/197443)

**Merged into Home Assistant Core’s `dev` branch on 30 December 2026** ([25bf349](https://github.com/home-assistant/core/commit/25bf349af88a1db0c92efef4e3773117fc3672b6)). The fix adds the outdoor coil temperature (T3) when the device reports it and gives the outdoor ambient temperature (T4) its own translation key. The existing outdoor temperature sensor keeps its name.

### Do I still need the script?

[Core 2026.12.4](https://github.com/home-assistant/core/blob/2026.12.4/homeassistant/components/midea/sensor.py#L165-L166) still has the original sensor definitions. If your installed Core release includes the fix, skip the script. After upgrading to a fixed release, leave the built-in files in place. Do not restore backups from an older release.

If you are unsure, run only `--check` as described below. It checks the current container, so an earlier local patch and the upstream fix can give the same result. It cannot verify device readings or translations. The messages are in Hungarian.

| Check result | What to do |
| --- | --- |
| A két szenzorkulcs már helyes. | Both sensor keys are present. No action needed. |
| Alkalmazható. | The original definitions match. You can apply the workaround if needed. |
| Eltérő sensor.py | Stop and review the installed source before making changes. |

### Workaround for affected versions

[Download script](https://raw.githubusercontent.com/sclgroup/Home-Assistant/main/midea/midea-fix.sh) · [Source](midea-fix.sh)

**Home Assistant OS with Advanced SSH & Web Terminal.** This edits the running Core container. Make a backup first. Review the script before granting Docker access. If needed, turn off Protection mode for the terminal app and restart the app. Restore protection and restart the app after use.

Save the script next to `configuration.yaml`. Run these commands individually from the SSH app. Check first. Apply only if the check reports “Alkalmazható”. Restart Core only after successful changes (“Sikeres művelet”).

```sh
sh /homeassistant/midea-fix.sh --check
sh /homeassistant/midea-fix.sh --apply
ha core restart
```

Check the Midea device’s diagnostic entities after restart. The script adds missing English labels and Hungarian labels when the Hungarian translation file exists. It does not rename entity IDs or override custom names.

### Rollback

Originals are saved in `/config/midea-backups/` inside Core. Restore uses the latest backup only and refuses a different Core version or unexpected file contents. Restart Core after a successful restore.

```sh
sh /homeassistant/midea-fix.sh --restore
ha core restart
```

## Magyar útmutató

**A Home Assistant 2026. december 30-án beolvasztotta a javítást a Core `dev` ágába** ([PR #199235](https://github.com/home-assistant/core/pull/199235), [25bf349](https://github.com/home-assistant/core/commit/25bf349af88a1db0c92efef4e3773117fc3672b6)). A [Core 2026.12.4](https://github.com/home-assistant/core/blob/2026.12.4/homeassistant/components/midea/sensor.py#L165-L166) még a régi szenzordefiníciókat tartalmazza.

**Ha a telepített Core már tartalmazza a javítást, nincs szükség a szkriptre.** Frissítés után hagyd meg a gyári fájlokat. Korábbi verzióból származó mentést ne másolj vissza.

A javítás külön nevet ad a kültéri levegő hőmérsékletének (T4), és megjeleníti a kültéri hőcserélő hőmérsékletét (T3), ha a készülék közli ezt az értéket. A meglévő kültéri hőmérő megmarad.

### Ellenőrzés és ideiglenes javítás

A `--check` a futó konténerben ellenőrzi a szenzorkulcsokat. Ugyanazt az eredményt adhatja egy korábbi helyi javítás és a gyári megoldás esetén. A fordításokat és a mért értékeket külön ellenőrizd.

1. Készíts mentést. Nézd át a [szkriptet](midea-fix.sh), majd másold a `configuration.yaml` mellé. A szkript a futó Core konténer fájljait módosítja.
2. Az Advanced SSH & Web Terminal alkalmazásban a Docker eléréséhez szükség esetén kapcsold ki a Protection mode kapcsolót, majd indítsd újra az alkalmazást.
3. Az SSH terminálban futtasd a `sh /homeassistant/midea-fix.sh --check` parancsot. Ez nem ír fájlokat.
4. Csak „Alkalmazható” eredménynél futtasd a `sh /homeassistant/midea-fix.sh --apply` parancsot. Sikeres módosítás után indítsd újra a Core-t a `ha core restart` paranccsal.
5. Ellenőrizd a Midea eszköz diagnosztikai érzékelőit. Kapcsold vissza a védelmet, és indítsd újra a terminálalkalmazást.

Ha az ellenőrzés eredménye „A két szenzorkulcs már helyes”, nincs további teendő. „Eltérő sensor.py” esetén állj meg, és ellenőrizd a forráskódot. A frissítés felülírhatja a helyi módosításokat, ezért újabb alkalmazás előtt mindig futtasd az ellenőrzést.

**Visszaállítás** a legutóbbi mentésből a `sh /homeassistant/midea-fix.sh --restore` paranccsal lehetséges, azonos Core-verzión és ellenőrzött fájlokkal. Sikeres visszaállítás után indítsd újra a Core-t. A mentéseket a Core a `/config/midea-backups/` könyvtárban tárolja.
