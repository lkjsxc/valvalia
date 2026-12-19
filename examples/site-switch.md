# Switch and rollback

Claude runs these commands later, from this repository; no switch was performed here. First require sh tools/http-site-test.sh --systemd to pass against the live origin, including its same-port restart with the journal stream socket. Each attempt uses a fresh directory, so a previous failed release can remain in place.
~~~sh
set -eu
target/valvalia build examples/site/main.vva --library-dir library --grant output --grant listener=127.0.0.1:8798 --grant clock --grant ready --grant stop -o target/valvalia-site
site_release=$(sudo mktemp -d "/opt/valvalia-site/releases/programs-$(git rev-parse --short HEAD).XXXXXX"); sudo chmod 0755 "$site_release"
sudo install -m 0755 target/valvalia-site "$site_release/valvalia-site"
sudo cp /etc/systemd/system/valvalia-site.service "$site_release/previous.service"; sudo ln -s "$(readlink -f /opt/valvalia-site/current)" "$site_release/previous"
sudo ln -sfnT "$site_release" /opt/valvalia-site/.programs-attempt
sudo ln -sfnT "$site_release" /opt/valvalia-site/.programs-next; sudo mv -Tf /opt/valvalia-site/.programs-next /opt/valvalia-site/current
sudo install -m 0644 examples/valvalia-site.service /etc/systemd/system/valvalia-site.service
sudo systemctl daemon-reload; sudo systemctl restart valvalia-site
sh tools/http-site-test.sh --systemd
~~~
Rollback the recorded attempt after activation; safe to retry from a fresh shell, including after the current pointer was restored:
~~~sh
set -eu; site_failed=$(readlink -f /opt/valvalia-site/.programs-attempt); site_previous=$(readlink -f "$site_failed/previous")
site_current=$(readlink -f /opt/valvalia-site/current); test "$site_current" = "$site_failed" || test "$site_current" = "$site_previous"
sudo cp "$site_failed/previous.service" /etc/systemd/system/valvalia-site.service
sudo ln -sfnT "$site_previous" /opt/valvalia-site/.programs-rollback
sudo mv -Tf /opt/valvalia-site/.programs-rollback /opt/valvalia-site/current
sudo systemctl daemon-reload; sudo systemctl restart valvalia-site
~~~
