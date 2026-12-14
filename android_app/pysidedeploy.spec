[app]
title = Jarvis
project_dir = .
input_file = main.py
exec_directory = .
icon = /home/artem/.local/lib/python3.12/site-packages/PySide6/scripts/deploy_lib/pyside_icon.jpg

[python]
android_packages = buildozer,Cython

[qt]
modules = Core,Gui,Network,Qml,Quick,QuickControls2,QuickLayouts
qml_files = ui/qml/Android.qml
excluded_qml_plugins = QtCharts,QtQuick3D,QtSensors,QtTest,QtWebEngine

[android]
arch = aarch64
wheel_pyside = /home/artem/.cache/jarvis/android-wheels/6.12.1/aarch64/pyside6-6.12.1-6.12.1-cp310-abi3-android_aarch64.whl
wheel_shiboken = /home/artem/.cache/jarvis/android-wheels/6.12.1/aarch64/shiboken6-6.12.1-6.12.1-cp310-abi3-android_aarch64.whl
plugins = platforms_qtforandroid

[buildozer]
mode = debug
ndk_path = /home/artem/.pyside6_android_deploy/android-ndk/android-ndk-r28c
sdk_path = /home/artem/.pyside6_android_deploy/android-sdk
arch = aarch64
local_libs = plugins_platforms_qtforandroid
jars_dir = /home/artem/my_dir/projects/Python/JARVIS/android_app/deployment/jar/PySide6/jar
recipe_dir = /home/artem/my_dir/projects/Python/JARVIS/android_app/deployment/recipes

