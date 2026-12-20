# Midea outdoor temperature sensors

[Download script](https://raw.githubusercontent.com/sclgroup/Home-Assistant/main/midea/midea-fix.sh) · [Source](midea-fix.sh) · [Magyar útmutató](#magyar-útmutató) · [Upstream PR #199235](https://github.com/home-assistant/core/pull/199235)

Temporary community workaround for [issue #197443](https://github.com/home-assistant/core/issues/197443). It gives the outdoor ambient temperature its own translation key and adds the outdoor coil temperature if reported by the device. It preserves the existing outdoor temperature sensor. Script messages are in Hungarian.

**Home Assistant OS with Advanced SSH & Web Terminal.** This edits the running Core container. Make a backup first. Review the script before granting Docker access. If needed, turn off Protection mode for the terminal app and restart the app. Restore protection and restart the app after use.

Save the script next to `configuration.yaml`. Run these commands individually from the SSH app. Check first. Apply only if the check reports “Alkalmazható”. Restart Core only after successful changes (“Sikeres művelet”).

```sh
sh /homeassistant/midea-fix.sh --check
sh /homeassistant/midea-fix.sh --apply
ha core restart
```

Check the Midea device’s diagnostic entities after restart. The script adds missing English labels and Hungarian labels when the Hungarian translation file exists. It does not rename entity IDs or override custom names.

Core updates can replace these edits. Run the check again after an update. If both keys are present (“A két szenzorkulcs már helyes”), skip the patch. This check alone does not verify translations or device readings. If the source differs (“Eltérő sensor.py”), stop and review the new version.

### Rollback

Originals are saved in `/config/midea-backups/` inside Core. Restore uses the latest backup only and refuses a different Core version or unexpected file contents. Restart Core after a successful restore.

```sh
sh /homeassistant/midea-fix.sh --restore
ha core restart
```

## Magyar útmutató

A javítás külön nevet ad a kültéri levegő hőmérsékletének, és megjeleníti a kültéri hőcserélő hőmérsékletét, ha a készülék közli ezt az értéket. A meglévő kültéri hőmérő megmarad.

1. Készíts mentést. Nézd át a szkriptet, majd másold a `configuration.yaml` mellé. A szkript a futó Core konténer fájljait módosítja.
2. Az Advanced SSH & Web Terminal alkalmazásban a Docker eléréséhez szükség esetén kapcsold ki a Protection mode kapcsolót, majd indítsd újra az alkalmazást.
3. Az SSH terminálban futtasd a `sh /homeassistant/midea-fix.sh --check` parancsot. Ez nem ír fájlokat.
4. Csak „Alkalmazható” eredménynél futtasd a `sh /homeassistant/midea-fix.sh --apply` parancsot. Sikeres módosítás után indítsd újra a Core-t a `ha core restart` paranccsal.
5. Ellenőrizd a Midea eszköz diagnosztikai érzékelőit. Kapcsold vissza a védelmet, és indítsd újra a terminálalkalmazást.

Core-frissítés után ismételd meg az ellenőrzést. Ha mindkét szenzorkulcs már helyes, a javítás kihagyható. Eltérő forráskód esetén kézi ellenőrzés szükséges.

**Visszaállítás** a legutóbbi mentésből a `sh /homeassistant/midea-fix.sh --restore` paranccsal lehetséges, azonos Core-verzión és ellenőrzött fájlokkal. Sikeres visszaállítás után indítsd újra a Core-t. A mentéseket a Core a `/config/midea-backups/` könyvtárban tárolja.
