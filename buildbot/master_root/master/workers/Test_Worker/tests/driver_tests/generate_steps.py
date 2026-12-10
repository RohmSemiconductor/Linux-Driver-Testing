import pytest
import subprocess
import sys
import os
from step_files import list_test_files
from pathlib import Path
#sys.path.append(os.path.abspath("."))
sys.path.append(str(Path('./configs').absolute()))
product = sys.argv[1]
test_type = sys.argv[2]

pwd = os.getcwd()
if test_type == 'pmic':
    pwd = pwd + '/'+product
elif test_type == 'sensor':
    pwd = pwd + '/'+product
elif test_type == 'addac':
    pwd = pwd + '/'+product
elif test_type == 'dts':
    dts = sys.argv[3]
    pwd = pwd + '/'+product+'/dts/'+dts

for i in list_test_files(pwd):
    print(i)
