# PT deployment Guide

## Status Quo
The current live model is hosted on a virtual server at "STRATO GmbH". The Operation system is Linux running the distro Ubuntu on version 24.04.

## Deployment Process

1. Create a new user on the Linux server, give him sudo permissions and login. Everything done as the Root user
```sh
sudo useradd -m -s /bin/bash {username}
sudo usermod -aG sudo {username}
su - {username}
```

2. Create a new directory on the server, where the source code of the modules will be stored. Then enter the directory
```sh
mkdir ~/{directory_name}
cd ~/{directory_name}
```

3. Install git, nginx,python pip, and clone the repository into the directory
```sh
sudo apt update && sudo apt install git
sudo apt install python3 python3-pip
sudo apt install nginx
git clone https://github.com/url/to/the/repository.git
```

4. After the downloading finishes, navigate to the root directory of the source code and download all necessary dependencies while the virtual environmeent is active
```sh
cd ~/{directory_name}/subdomain # Move to the Root directory
python3 -m venv .venv # one time command, creates the virtual environment
source .venv/bin/activate # Routine command used to activate the virtual environment
pip install .   # download of the dependencies listed in the requirments.toml
                # virtual environment has to be activated before running this command
```

5. After the download finishes create and enter the Gunicord Service file
```sh
sudo touch /etc/systemd/system/{service_name}.service
sudo nano /etc/systemd/system/{service_name}.service
```

6. In the nano editor, enter this PT Module specific subdomain configuration
```ini
[Unit]
Description=Gunicorn instance to serve subdomain
After=network.target

[Service]
# User running the app
User={userename}
Group=www-data

# CRITICAL: This directory must be where main.py is located.
# This ensures the app looks for 'app/instance/wbgym.db' from the right place.
WorkingDirectory=/home/{directory_name}/subdomain/src

# The Environment PATH usually points to your .venv/bin folder
Environment="PATH=/home/{directory_name}/subdomain/.venv/bin"

# ExecStart command:
# 1. Full path to gunicorn (from the 'which gunicorn' step)
# 2. --workers 3 (standard calculation is 2 * CPUs + 1)
# 3. --bind unix:subdomain.sock (Uses a socket file, faster/safer than IP:Port for Nginx)
# 4. main:app (The file main.py : The variable 'app' inside it)
ExecStart=/home/{directory_name}/subdomain/.venv/bin/gunicorn --workers 6 --bind unix:subdomain.sock -m 007 main:app

[Install]
WantedBy=multi-user.target
```

7. Create an nginx file and write the following content
```sh
sudo touch /etc/nginx/sites-available/{file_name}   # the file should not carry a file extention
                                                    # the sudo password will be needed
sudo nano /etc/nginx/sites-available/{file_name}
```

8. In the nano editor, enter this PT Module specific nginx configuration.
```nginx
server {
    server_name {Server IP} pt.wbgym.de;

    # Let's Encrypt verification
    location /.well-known/acme-challenge/ {
        root /var/www/certbot;
    }

    location / {
        include proxy_params;
        # This tells Nginx to talk to your Gunicorn socket file
        proxy_pass http://unix:subdomain.soc;
    }

    listen 443 ssl; # managed by Certbot
    include /etc/letsencrypt/options-ssl-nginx.conf; # managed by Certbot
    ssl_dhparam /etc/letsencrypt/ssl-dhparams.pem; # managed by Certbot
}

server {
    listen 80;
    server_name {Server IP} pt.wbgym.de;

    location /.well-known/acme-challenge/ {
        root /var/www/certbot;
    }

    location / {
        return 301 https://$host$request_uri;
    }
}
```

9. Activate and Start the Systemd Gunicorn service
Because the Daemon and the nginx have been configured, we can now start the daemon on the servon
```sh
sudo systemctl daemon-reload    # server rechecks all the daemon services
sudo systemctl start {service_name}.service # starts the service immediately
sudo systemectl enablee {service_name.servive} # service automatically starts on system reboot
```

10. Activate nginx and restart the web Server
Right now the nginx file from step 7 ist sitting idle. To activate it, a symbolic link (symlink) to the 'sites-availble\ has to be created and the syntax of the nginx configuration has to be verified for it's validity and correctness. After that we restart the nginx server
```sh
sudo ln -s /etc/nginx/sites-available/{file_name} /etc/nginx/sites-enabled/ # creation of the symlink to active the nginx server block configuration
sudo nginx -t   # testing of the validity and correctness of the nginx configurations

sudo systemctl restart nginx    # restart the nginx server to apply the newe changes to the Daemon
```

## Automatic Backups

The database is backed up to `src/instance/backup/` every hour from 05:00 to 23:00 and at 02:00 (Berlin time), but only while at least one module is active. A systemd timer starts the backup command. More about the backups: [Backups](../../backups.md).

1. Create the backup service. Use the same `User`, `Group`, `WorkingDirectory` and `PATH` as in the Gunicorn service from step 6
```sh
sudo nano /etc/systemd/system/{service_name}-backup.service
```
```ini
[Unit]
Description=Back up the subdomain database

[Service]
Type=oneshot
User={username}
Group=www-data
WorkingDirectory=/home/{directory_name}/subdomain/src
ExecStart=/home/{directory_name}/subdomain/.venv/bin/flask --app main backup
```

2. Create the timer
```sh
sudo nano /etc/systemd/system/{service_name}-backup.timer
```
```ini
[Unit]
Description=Back up the subdomain database hourly, less often at night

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

**After every deployment**, check in the admin panels which modules are active: `src/app/data/module_status.json` is tracked by Git, so a `git pull` can change it. If all modules are inactive there, no scheduled backups are made.

## Routine Commands

To check if the site is running, run the following command:
```sh
sudo systemctl status {service_name}.service
```

To view the real-time scrolling logs generated by the python backend, use this command:
```sh
sudo journalctl -u {service_name}.service -f
```

To check the live logs of the nginx for an error if a bad gateway (error code: 502) error has been reached
```sh
sudo tail -f /var/log/nginx/error.log
```