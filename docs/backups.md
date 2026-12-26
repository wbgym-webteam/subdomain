# Backups

--> [_Homepage_](index.md)

All modules share one SQLite database (`src/instance/wbgym.db`). Every backup is a complete copy of it in `src/instance/backup/`, for example `2026-12-26_14-00-00_bu.db` (Berlin time).

**The files contain login codes. Never commit or share them.**

## When a backup is made

- **On schedule**, while at least one module is active: every hour from 05:00 to 23:00, and at 02:00. This needs the [timer](#setting-up-the-timer).
- **Always**: before and after an Excel import, after the selection engine has saved a result, when a module is switched on or off, before a restore, and with "Back up now".

If the backup before an import or a restore fails, the import or restore is cancelled. In all other cases you only get a warning.

Backups older than 30 days are deleted when a new one is made. The newest 20 are always kept.

## Using them

The "Backups" section is in the admin panel of each module.

- **Compare** shows what restoring would change in this module. "Comes back" is only in the backup, "is lost" is only on the site, "changes" is in both but different.
- **Restore** shows the same and then asks for confirmation. It only replaces the data of this module. The state before that is saved as a new backup, so a restore can be undone.
- **Download** saves the file on your computer. Do this now and then, because the backups are on the same server as the site.

A restore also brings back the login codes from the backup. Codes from a later import stop working.

## Setting up the timer

This is needed once per server. Replace `{service_name}`, `{username}` and `{path}` with your own values. `{path}` is the folder with the `src` folder in it.

1. Create the backup service
```sh
sudo nano /etc/systemd/system/{service_name}-backup.service
```
```ini
[Unit]
Description=Back up the subdomain database

[Service]
Type=oneshot
# Has to be the same user as in the Gunicorn service
User={username}
WorkingDirectory={path}/src
ExecStart={path}/.venv/bin/flask --app main backup
```
If the site runs with Docker Compose, use these lines in the `[Service]` part instead:
```ini
Type=oneshot
WorkingDirectory={path}
ExecStart=/usr/bin/docker compose exec -T web uv run flask --app main backup
```

2. Create the timer
```sh
sudo nano /etc/systemd/system/{service_name}-backup.timer
```
```ini
[Unit]
Description=Back up the subdomain database

[Timer]
OnCalendar=*-*-* 02,05..23:00:00 Europe/Berlin
Persistent=true

[Install]
WantedBy=timers.target
```

3. Test the backup once, then start the timer
```sh
sudo systemctl daemon-reload
sudo systemctl start {service_name}-backup.service      # makes one backup now, if a module is active
sudo journalctl -u {service_name}-backup.service -n 20  # shows the created file or the error
sudo systemctl enable --now {service_name}-backup.timer
systemctl list-timers {service_name}-backup.timer       # shows when it runs next
```

Which modules are active is stored in `src/app/data/module_status.json`. The app creates this file with all modules inactive. It is not in Git, so a deployment does not change it. On a new server, activate the modules in the admin panels, otherwise no scheduled backups are made.

## For developers

- `src/app/backup.py`: creating, cleaning up, comparing and restoring. The tables of each module are listed in `MODULES`. If you add a table to a module, add it there too, otherwise it is not restored.
- `src/app/backup_views.py`: routes, the timer command and the helpers for the other views. Call `backup_before_change()` before overwriting data and `backup_after_change()` after changing it.
- `flask --app main backup` (in `src/`) runs the scheduled backup by hand.
- `python -m unittest discover tests` runs the tests. They work on a temporary copy, never on the real database.
