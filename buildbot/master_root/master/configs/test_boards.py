test_boards ={}

test_boards['pmic'] = {
    'power_ports':{
        '0':{
            'beagle1':{
                'name':'beagle1',
                'products':['bd9576', 'bd71847'],
                'power_port':'1',
                'arch':'arm32',
            }
        },
        '1':{
            'beagle2':{
                'name':'beagle2',
                'products':['bd71815'],
                'power_port':'2',
                'arch':'arm32',
            }
        },
       '2':{
            'beagle3':{
                'name':'beagle3',
                'products':['bd71828'],
                'power_port':'3',
                'arch':'arm32',
            },
        },
        '4':{
            'beagle5':{
                'name':'beagle5',
                'products':['bd96801', 'bd71837', 'bd96802'],
                'power_port':'4',
                'arch':'arm32',
            },
        },
        '5':{
            'beagle6':{
                'name':'beagle6',
                'products':['bd96805','bd96806'],
                'power_port':'5',
                'arch':'arm32',
            }
        },
        '6':{
            'beagle7':{
                'name':'beagle7',
                'products':['bd72720'],
                'power_port':'5',
                'arch':'arm32',
            }
        }
    } # end of pmic 'power_ports'
} # end of pmic


test_boards['accelerometer'] = {
    'power_ports':{
        '3':{
            'beagle4':{
                'name':'beagle4',
                'power_port':'3',
                'products':['kx022acr_z', 'kx132acr_lbz'],
                'arch':'arm32',
            }
        }
    }
}

test_boards['generic_sensor'] = {
    'power_ports':{
        '3':{
            'beagle4':{
                'name':'beagle4',
                'power_port':'3',
                'products':['bm1390', 'bu27034'],
                'arch':'arm32',
            }
        }
    }
}

test_boards['addac'] = {
    'power_ports':{
        '5':{
            'beagle6':{
                'name':'beagle6',
                'power_port':'5',
#                'products':['bd79703','bd79701'],
                'products':['bd79703'],
                'arch':'arm32',
            }
        }
    }
}
