#!/system/bin/sh
awk '/ConfigKey.*&quot;<WIFI_SSID>&quot;WPA_PSK/{f=1} f&&/PreSharedKey/{print; exit}' /data/misc/apexdata/com.android.wifi/WifiConfigStore.xml | sed -e 's/.*PreSharedKey">//' -e 's/&quot;//g' -e 's/<.*//' | awk '{print length($0)}'
