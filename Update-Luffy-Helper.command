#!/bin/zsh
cd "${0:A:h}" || exit 1
python3 -I native/update.py
result=$?
printf '\n按回车关闭窗口…'
read
exit $result
