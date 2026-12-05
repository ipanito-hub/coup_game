[app]
title = Переворот
package.name = coup
package.domain = org.coup
source.dir = .
source.include_exts = py,png,jpg,kv,atlas,txt,json,wav,mp3,ogg
version = 0.1

# Оставляем только то, что реально нужно рантайму игры
requirements = python3,kivy==2.3.0

orientation = portrait
fullscreen = 0

# Разрешения для локальной сети и сокетов
android.permissions = INTERNET,ACCESS_NETWORK_STATE,ACCESS_WIFI_STATE,CHANGE_WIFI_MULTICAST_STATE

android.api = 33
android.minapi = 24
android.ndk = 25b

# Для первой тестовой сборки оставь только arm64-v8a:
# это ускорит сборку в 2 раза и снизит риск падений.
# Для релизного маркета вернешь обе: arm64-v8a, armeabi-v7a
android.archs = arm64-v8a

android.allow_backup = True
android.accept_sdk_license = True
