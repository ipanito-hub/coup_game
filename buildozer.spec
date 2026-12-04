[app]
title = Переворот
package.name = coup
package.domain = org.coup
source.dir = .
source.include_exts = py,png,jpg,kv,atlas,txt,json
version = 0.1
requirements = python3==3.11.9,hostpython3==3.11.9,kivy==2.3.1,cython==3.0.11
orientation = portrait
fullscreen = 0
android.permissions = INTERNET
android.api = 31
android.minapi = 24
android.ndk = 25b
android.archs = arm64-v8a, armeabi-v7a
android.allow_backup = True
android.accept_sdk_license = True

# Принудительно собираем проблемные пакеты из исходников
android.skip_update = True
android.p4a_whitelist = charset-normalizer,urllib3,requests
