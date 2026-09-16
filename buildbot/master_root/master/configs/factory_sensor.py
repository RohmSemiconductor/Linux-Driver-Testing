import functools
import string

from buildbot.plugins import util, steps
from factory_helpers import *
from test_boards import *

import test_config as config

factory_sensor_test = util.BuildFactory()

def build_test_module_accelerometer(product, test_type):
    extract_dts_error_partial = functools.partial(extract_dts_error, product=product, test_type=test_type)
    doStepIf_dts_test_preparation_partial = functools.partial(doStepIf_dts_test_preparation, product=product)

    factory_sensor_test.addStep(steps.SetPropertyFromCommand(
        command=['make'],
        env={
            "KERNEL_DIR": "../../",
            "CC": f"{config.ARM32_COMPILER_PATH}arm-none-eabi-",
            "PWD": "./",
            "DTS_FILE": f"{product}_test.dts",
            "TEST_TARGET": product,
        },
        workdir=util.Interpolate('../../Linux_Worker/%(prop:linuxdir)s/build/_test-kernel-modules/generic_accel_test'),
        doStepIf=doStepIf_dts_test_preparation_partial,
        hideStepIf=skipped,
        extract_fn=extract_dts_error_partial,
        name=product+": Build test module"
        ))

def build_dtbo_accelerometer(product, test_type):
    extract_dts_error_partial = functools.partial(extract_dts_error, product=product, test_type=test_type)
    doStepIf_dts_test_preparation_partial = functools.partial(doStepIf_dts_test_preparation, product=product)

    factory_sensor_test.addStep(steps.SetPropertyFromCommand(
        command=['./makedtb', '-i', 'generic_accel_test/'+product+'_test.dts','-o', 'dtbo', '-n', 'generic_accel_test/'+product+'_test'],
        env={
            "KERNEL_DIR": "../",
            "CC": f"{config.ARM32_COMPILER_PATH}arm-none-eabi-",
            "TEST_TARGET": product,
        },
        workdir=util.Interpolate('../../Linux_Worker/%(prop:linuxdir)s/build/_test-kernel-modules/'),
        doStepIf=doStepIf_dts_test_preparation_partial,
        hideStepIf=skipped,
        extract_fn=extract_dts_error_partial,
        name=product+": Build dtbo"
        ))



def initialize_sensor_report(product):
    doStepIf_initialize_product_partial = functools.partial(doStepIf_initialize_product, product=product)
    factory_sensor_test.addStep(steps.ShellCommand(
        command=["python3", "report_janitor.py", "initialize_product", "sensor", product],
        workdir="../tests",
        name="Initialize test report: "+product,
        doStepIf=doStepIf_initialize_product_partial,
        ))


def run_accelerometer_tests(sensor_type:str ="accelerometer"):
    if sensor_type in test_boards:
        for power_port in test_boards[sensor_type]['power_ports']:
            for test_board in test_boards[sensor_type]['power_ports'][power_port]:
                for product in test_boards[sensor_type]['power_ports'][power_port][test_board]['products']:
                    initialize_sensor_report(product)

                    if sensor_type == "accelerometer":
                        build_dtbo_accelerometer(product, test_type='sensor')
                        build_test_module_accelerometer(product, test_type='accelerometer')
                    else:
                        generate_dts(factory_sensor_test, product, 'default')
                        copy_generated_dts(factory_sensor_test, product, 'default')
                        build_dtbo(factory_sensor_test, product, "default", test_type="sensor")
                        build_dts(factory_sensor_test, product, "default", test_type="sensor")

                    dts_report(factory_sensor_test, product, 'default')
                    if sensor_type == "accelerometer":
                        copy_test_kernel_modules_to_nfs(factory_sensor_test,
                                                        product,
                                                        'default',
                                                        generic_module='generic_accel_test')
                    else:
                        copy_test_kernel_modules_to_nfs(factory_sensor_test,
                                                        product, "default")

                    initialize_driver_test(factory_sensor_test,
                                        power_port,
                                        test_board,
                                        product, 'default',
                                        test_type='sensor',
                                        result_dir='sensor'
                                        )
                    generate_driver_tests(factory_sensor_test,
                                        power_port,
                                        test_boards[sensor_type]['power_ports'][power_port][test_board]['name'],
                                        product,
                                        test_type="sensor",
                                        dts="default",
                                        result_dir='sensor'
                                        )

                    finalize_product(factory_sensor_test, product, "sensor")


set_factory_type(factory_sensor_test, 'sensor')
run_accelerometer_tests()
run_accelerometer_tests('generic_sensor')
copy_temp_results(factory_sensor_test)
save_properties(factory_sensor_test, "sensor")
