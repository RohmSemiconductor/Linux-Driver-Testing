import sys
import os
import re
sys.path.append(os.path.abspath("./configs"))

from factory_helpers import *

from projects import *
import test_config as config

def check_boneblack_old_dir(step):
    projects = ["linux_fast_test", "linux_local_test"]

    if step.getProperty('project') in projects:
        return 'False'
    elif re.search('^next.*', step.getProperty('commit-description')):    #check for linux next
        return 'False'
    else:
        git_ver = tagConvert(step.getProperty('commit-description'))
        if git_ver[0] > 6:
            return 'False'
        elif git_ver[0] == 6:
            if math.floor(git_ver[1]) <= 1:
                return 'True'
            else:
                return 'False'
        else:
            return 'True'

def extract_boneblack_dts(rc, stdout, stderr):
    if rc != 0:
        return {'boneblack_dts_failed': 'True', 'preparation_step_failed':'True' }
    if rc == 0:
        return {'preparation_step_failed':'False'}

def initialize_test_report(project_name):
    project = projects[project_name]

    project["factory"].addStep(steps.ShellCommand(
        command=["python3", "report_janitor.py", "initialize_report", project["builderNames"][0], util.Property('commit-description'), util.Property('revision')],
        workdir="../../Test_Worker/tests",
        name="Initialize test report",
        doStepIf=util.Property('git_bisecting') != 'True'
    ))

def initialize_dashboard_report(project_name):
    project = projects[project_name]

    project["factory"].addStep(steps.ShellCommand(
        command=["python3", "report_janitor.py", "dash_init", config.DASHBOARD_REPO_DIR,
                 project["builderNames"][0],
                 dashboard_source(project["builderNames"][0]) or "development",
                 util.Property('commit-description', default=""),
                 util.Property('revision', default=""),
                 util.Property('branch', default=""),
                 util.Interpolate("%(prop:builddir)s/build")],
        workdir="../../Test_Worker/tests",
        name="Initialize dashboard report",
        hideStepIf=skipped,
        flunkOnFailure=False,
        haltOnFailure=False,
        warnOnFailure=False,
        doStepIf=dashboard_enabled
    ))

def doStepIf_dtc_boneblack(step):
    if step.getProperty('kernel_build_failed') != 'True':
        if check_boneblack_old_dir(step) != 'True':
            return True
        else:
            return False
    else:
        return False

def doStepIf_convert_boneblack_dts(step):
    # The dtb in tftpboot is only valid for this build when the kernel and
    # the dtc step succeeded. Otherwise it is left over from an earlier build.
    return (step.getProperty('kernel_build_failed') != 'True' and
            step.getProperty('boneblack_dts_failed') != 'True')

def doStepIf_dtc_boneblack_old_dir(step):
    if step.getProperty('kernel_build_failed') != 'True':
        if check_boneblack_old_dir(step) == 'True':
            return True
        else:
            return False
    else:
        return False

def doStepIf_linux_stable_copy_config(step):
    if step.getProperty('project') == "linux_stable" or step.getProperty('project') == "test_linux":
        if step.getProperty('branch') != "linux-rolling-stable":
            return True
        else:
            return False
    else:
        return False

def doStepIf_linux_not_stable_copy_config(step):
    if step.getProperty('project') == "test_linux" or step.getProperty('project') == "linux-next":
        return False
    elif step.getProperty('project') != "linux_stable":
        return True
    else:
        if step.getProperty('branch') == "linux-rolling-stable":
            return True
        else:
            return False

def doStepIf_linux_next_copy_config(step):
    if step.getProperty('project') == "linux-next":
        return True
    else:
        return False

def extract_make_kernel(rc, stdout, stderr):
    if rc != 0:
        return {'kernel_build_failed':'True', 'preparation_step_failed':'True', 'kernel_error_stderr':stderr}
    if rc == 0:
        return {'preparation_step_failed':'False'}

def build_kernel_arm32(project_name):
    project = projects[project_name]

    if "local" in project["kernel"]:
        project["factory"].addStep(steps.ShellCommand(
            command=["git", "checkout", project["kernel"]["branch"]],
            workdir=project["kernel"]["local"],
            name="Checkout local kernel sources",
            hideStepIf=skipped,
            doStepIf=util.Property("preparation_step_failed") != "True"
        ))
        project["factory"].addStep(steps.ShellCommand(
            command=["rsync", "-lvr", f"{project["kernel"]["local"]}/.", "."],
            workdir="build",
            name="Update Linux source files locally",
            hideStepIf=skipped,
            doStepIf=util.Property("git_bisect_state") != "running"
        ))
    elif "linux_next" == project_name:
        project["factory"].addStep(steps.Git(
            repourl=project["kernel"]["remote"],
            branch=project["kernel"]["branch"],
            mode="full",
            method="clobber",
            getDescription={"tags":True},
            name="Update Linux source files from Git",
            tags=True,
            doStepIf=util.Property("git_bisect_state") != "running"
        ))
    else:
        project["factory"].addStep(steps.Git(
            repourl=project["kernel"]["remote"],
            branch=project["kernel"]["branch"],
            mode="full",
            getDescription={"tags":True},
            name="Update Linux source files from Git",
            tags=True,
            doStepIf=util.Property("git_bisect_state") != "running"
        ))

    initialize_test_report(project_name)
    initialize_dashboard_report(project_name)

    ### Copy Linux stable config
    project['factory'].addStep(steps.FileDownload(
        mastersrc=util.Interpolate("../../../compilers/kernel_configs/arm32_bbb_%(prop:branch)s.config"),
        workerdest=".config",
        name=util.Interpolate("Copy %(prop:branch)s config to build directory"),
        doStepIf=doStepIf_linux_stable_copy_config,
        hideStepIf=skipped
        ))

    ### Copy mainline config if kernel version is different than stable
    project['factory'].addStep(steps.FileDownload(
        mastersrc="../../../compilers/kernel_configs/arm32_bbb_linux_mainline.config",
        workerdest=".config",
        name="Copy mainline kernel config to build directory",
        doStepIf=doStepIf_linux_not_stable_copy_config,
        hideStepIf=skipped
        ))

    ### Copy linux-next config if kernel version is linux-next
    project['factory'].addStep(steps.FileDownload(
        mastersrc="../../../compilers/kernel_configs/arm32_bbb_test_linux.config",
        workerdest=".config",
        name="Copy linux-next kernel config to build directory",
        doStepIf=doStepIf_linux_next_copy_config,
        hideStepIf=skipped
        ))

    project['factory'].addStep(steps.ShellCommand(
        command=["make", "-j8", "ARCH=arm", f"CROSS_COMPILE={config.ARM32_COMPILER_PATH}arm-none-eabi-", "LOADADDR=0x80008000", "olddefconfig"],
        name="Update kernel config if needed"
        ))

    project['factory'].addStep(steps.FileUpload(
        workersrc=".config",
        masterdest="/tmp/rohm_linux_driver_tests/temp_results/kernel.config",
        name="Copy kernel config to results"
        ))

    project['factory'].addStep(steps.SetPropertyFromCommand(
        command=["ccache", "make", "-j8", "ARCH=arm", f"CROSS_COMPILE={config.ARM32_COMPILER_PATH}arm-none-eabi-", "LOADADDR=0x80008000"],
        name="Build kernel binaries",
        extract_fn=extract_make_kernel
        ))

    project['factory'].addStep(steps.ShellCommand(
        command=["python3", "report_janitor.py", "kernel_error", util.Property('kernel_error_stderr')],
        workdir="../../Test_Worker/tests",
        name="Write kernel make stderr to log",
        doStepIf=util.Property('kernel_build_failed') == 'True',
        hideStepIf=skipped
        ))

    project['factory'].addStep(steps.ShellCommand(
        command=["make", "-j8", "ARCH=arm", f"CROSS_COMPILE={config.ARM32_COMPILER_PATH}arm-none-eabi-", "LOADADDR=0x80008000", f"INSTALL_MOD_PATH={config.NFS_PATH}", "modules_install"],
        name="Install kernel modules",
        doStepIf=util.Property('kernel_build_failed') != 'True'
        ))

    if project_name == 'linux_rohm_devel' or project_name == 'linux_fast_test':
        project['factory'].addStep(steps.SetPropertyFromCommand(
            command=["dtc", "-@", "-I", "dts", "-O", "dtb", "-o", "arch/arm/boot/dts/ti/omap/am335x-boneblack.dtb", "arch/arm/boot/dts/ti/omap/.am335x-boneblack.dtb.dts.tmp"],
            name="Build Beagle device tree source binaries",
            extract_fn=extract_boneblack_dts,
            ))
    else:
        project['factory'].addStep(steps.SetPropertyFromCommand(
            command=["dtc", "-@", "-I", "dts", "-O", "dtb", "-o", "arch/arm/boot/dts/ti/omap/am335x-boneblack.dtb", "arch/arm/boot/dts/ti/omap/.am335x-boneblack.dtb.dts.tmp"],
            name="Build Beagle device tree source binaries",
            extract_fn=extract_boneblack_dts,
            hideStepIf=skipped,
            doStepIf=doStepIf_dtc_boneblack,
            ))

        ### For Linux version <= 6.1
        project['factory'].addStep(steps.SetPropertyFromCommand(
            command=["dtc", "-@", "-I", "dts", "-O", "dtb", "-o", "arch/arm/boot/dts/am335x-boneblack.dtb", "arch/arm/boot/dts/.am335x-boneblack.dtb.dts.tmp"],
            name="Build Beagle device tree source binaries(old dir)",
            extract_fn=extract_boneblack_dts,
            hideStepIf=skipped,
            doStepIf=doStepIf_dtc_boneblack_old_dir
            ))

def copy_kernel_binaries_to_tftpboot(project_name):
    project = projects[project_name]

    if project_name == 'linux_rohm_devel' or project_name == 'linux_fast_test':
        project['factory'].addStep(steps.ShellSequence(
            commands=[
            util.ShellArg(command=['cp',"arch/arm/boot/dts/ti/omap/am335x-boneblack.dtb", config.TFTPBOOT_PATH], logname='Copy BeagleBone .dtb to tftpboot'),
            util.ShellArg(command=['cp',"arch/arm/boot/zImage", config.TFTPBOOT_PATH], logname='Copy zImage to tftpboot')
            ],
            name="Copy kernel binaries to tftpboot",
            doStepIf=util.Property('kernel_build_failed') != 'True' ,
            hideStepIf=skipped
            ))
    else:
        project['factory'].addStep(steps.ShellSequence(
            commands=[
            util.ShellArg(command=['cp',"arch/arm/boot/dts/ti/omap/am335x-boneblack.dtb", config.TFTPBOOT_PATH], logname='Copy BeagleBone .dtb to tftpboot'),
            util.ShellArg(command=['cp',"arch/arm/boot/zImage", config.TFTPBOOT_PATH], logname='Copy zImage to tftpboot')
            ],
            name="Copy kernel binaries to tftpboot",
            doStepIf=doStepIf_dtc_boneblack,
            hideStepIf=skipped
            ))

             ### For Linux version <= 6.1
        project['factory'].addStep(steps.ShellSequence(
            commands=[
            util.ShellArg(command=['cp',"arch/arm/boot/dts/am335x-boneblack.dtb", config.TFTPBOOT_PATH], logname='Copy BeagleBone .dtb to tftpboot'),
            util.ShellArg(command=['cp',"arch/arm/boot/zImage", config.TFTPBOOT_PATH], logname='Copy zImage to tftpboot')
            ],
            name="Copy kernel binaries to tftpboot(old dir)",
            doStepIf=doStepIf_dtc_boneblack_old_dir,
            hideStepIf=skipped
            ))

    project['factory'].addStep(steps.ShellCommand(
        command=["dtc", "-i", "dtb", "-O", "dts", "-f", "/var/lib/tftpboot/am335x-boneblack.dtb",
                 "-o", "/tmp/rohm_linux_driver_tests/temp_results/converted_am335x-boneblack.dtb.dts"],
        name="Convert BeagleBone .dtb to .dts",
        doStepIf=doStepIf_convert_boneblack_dts,
        hideStepIf=skipped
        ))

def update_test_kernel_modules(project_name):
    project = projects[project_name]

    if "local" in project["modules"]:
        project["factory"].addStep(steps.ShellCommand(
            command=["git", "checkout", project["modules"]["branch"]],
            workdir=project["modules"]["local"],
            name="Checkout local test kernel module sources",
            hideStepIf=skipped,
            doStepIf=util.Property("preparation_step_failed") != "True"
        ))
        project["factory"].addStep(steps.ShellCommand(
            command=["rsync", "-lvr", f"{project["modules"]["local"]}/.", "./_test-kernel-modules"],
            workdir="build",
            name="Update test kernel module source files locally",
            hideStepIf=skipped,
            doStepIf=util.Property('preparation_step_failed') != 'True'
        ))
    else:
        project["factory"].addStep(steps.Git(
            repourl=project["modules"]["remote"],
            branch=project["modules"]["branch"],
            alwaysUseLatest=True,
            mode="full",
            workdir="build/_test-kernel-modules",
            name="Update test kernel module source files from Git",
            hideStepIf=skipped,
            doStepIf=util.Property("preparation_step_failed") != "True"
        ))

def extract_make_overlay_merger(rc, stdout, stderr):
    if rc != 0:
        return {'overlay_merger_build_failed':'True', 'preparation_step_failed':'True', 'overlay_merger_stderr':stderr}
    if rc == 0:
        return {'preparation_step_failed':'False'}

def build_overlay_merger(project_name):
    project = projects[project_name]

    project['factory'].addStep(steps.SetPropertyFromCommand(
        command=["make"],
        env={
            "KERNEL_DIR": "../../",
            "CC": f"{config.ARM32_COMPILER_PATH}arm-none-eabi-",
            "PWD": "./",
        },
        workdir="build/_test-kernel-modules/overlay_merger",
        name="Build test kernel module: overlay_merger",
        hideStepIf=skipped,
        extract_fn=extract_make_overlay_merger,
        doStepIf=util.Property('preparation_step_failed') != 'True'
        ))

    project['factory'].addStep(steps.ShellCommand(
        command=["python3", "report_janitor.py", "overlay_merger_error", util.Property('overlay_merger_stderr')],
        workdir="../../Test_Worker/tests",
        name="Write overlay merger make stderr to log",
        doStepIf=util.Property('overlay_merger_build_failed') == 'True',
        hideStepIf=skipped
        ))

def copy_overlay_merger_to_nfs(project_name):
    project = projects[project_name]

    project['factory'].addStep(steps.ShellCommand(
        command=["cp", "_test-kernel-modules/overlay_merger/mva_overlay.ko", config.NFS_PATH],
        name="Copy overlay merger to nfs",
        hideStepIf=skipped,
        doStepIf=util.Property('preparation_step_failed') != 'True'
        ))

def extract_build_chipselect_spi0_dtbo(rc, stdout, stderr):
    if rc != 0:
        return {'chipselect_spi0_dtbo_build_failed':'True', 'chipselect_makedtb_stderr':stderr}
    if rc == 0:
        return {'chipselect_spi0_dtbo_build_failed':'False'}

def build_chipselect_spi0_dtbo(project_name):
    project = projects[project_name]

    project['factory'].addStep(steps.SetPropertyFromCommand(
        command=['./makedtb', '-i', 'chipselect/chipselect_spi0.dts','-o', 'dtbo', '-n', 'chipselect/chipselect_spi0'],
        env={
            "KERNEL_DIR": "../",
            "CC": f"{config.ARM32_COMPILER_PATH}arm-none-eabi-",
        },
        workdir="build/_test-kernel-modules",
        doStepIf=util.Property('preparation_step_failed') != 'True',
        hideStepIf=skipped,
        extract_fn=extract_build_chipselect_spi0_dtbo,
        name="Build SPI0 chipselect dtbo"
        ))

    project['factory'].addStep(steps.ShellCommand(
        command=["python3", "report_janitor.py", "chipselect_makedtb_error", util.Property('chipselect_makedtb_stderr')],
        workdir="../../Test_Worker/tests",
        name="Write chipselect_spi0 make stderr to log",
        doStepIf=util.Property('chipselect_spi0_dtbo_build_failed') == 'True',
        hideStepIf=skipped
        ))

def copy_chipselect_to_nfs(project_name):
    project = projects[project_name]

    project['factory'].addStep(steps.ShellCommand(
        command=["cp", "chipselect/chipselect_spi0.dtbo", config.NFS_PATH],
        workdir="build/_test-kernel-modules",
        name="Copy chipselect_spi0.dtbo to nfs",
        hideStepIf=skipped,
        doStepIf=util.Property('chipselect_spi0_dtbo_build_failed') == 'False'
        ))

def extract_get_timestamp(rc, stdout, stderr):
    stdout = stdout.split('\n')
    return {'timestamp':stdout[0], 'timestamped_dir':'test-results/'+stdout[0]}


def get_timestamp(project_name):
    project = projects[project_name]

    project['factory'].addStep(steps.SetPropertyFromCommand(
        command=["python3", "report_janitor.py", "get_timestamp"],
        workdir="../../Test_Worker/tests",
        name="Set timestamp property for results",
        extract_fn=extract_get_timestamp,
        doStepIf=util.Property('git_bisecting') != 'True'
        ))

def doStepIf_trigger_sensor_factory(step):
    if step.getProperty('preparation_step_failed') == 'False' and step.getProperty('iio_generic_buffer_found') == 'True':
        return True
    else:
        return False

def trigger_test_factories(project_name):
    project = projects[project_name]

    first_factory_set = []
    if "pmic" in config.FACTORIES:
        first_factory_set.append("scheduler-pmic_tests")
    if "sensor" in config.FACTORIES:
        first_factory_set.append("scheduler-sensor_tests")

    if "pmic" in config.FACTORIES or "sensor" in config.FACTORIES:
        project["factory"].addStep(steps.Trigger(
            schedulerNames=first_factory_set,
            updateSourceStamp=True,
            name="Trigger 'pmic' test factories",
            waitForFinish=True,
            set_properties={
                "iio_generic_buffer_found": util.Property("iio_generic_buffer_found"),
                "preparation_step_failed": util.Property("preparation_step_failed"),
                "git_bisecting": util.Property("git_bisecting"),
                "commit-description": util.Property("commit-description"),
                "timestamp": util.Property("timestamp"),
                "linuxdir": util.Property("buildername"),
                "chipselect_spi0_dtbo_build_failed": util.Property("chipselect_spi0_dtbo_build_failed"),
            },
        ))

    if "addac" in config.FACTORIES:
        project["factory"].addStep(steps.Trigger(
            schedulerNames=["scheduler-addac_tests"],
            updateSourceStamp=True,
            name="Trigger 'addac' test factories",
            waitForFinish=True,
            set_properties={
                "iio_generic_buffer_found": util.Property("iio_generic_buffer_found"),
                "preparation_step_failed": util.Property("preparation_step_failed"),
                "git_bisecting": util.Property("git_bisecting"),
                "commit-description": util.Property("commit-description"),
                "timestamp": util.Property("timestamp"),
                "linuxdir": util.Property("buildername"),
                "chipselect_spi0_dtbo_build_failed": util.Property("chipselect_spi0_dtbo_build_failed"),
            },
        ))

def download_test_boards(project_name):
    project = projects[project_name]

    project['factory'].addStep(steps.FileDownload(
        mastersrc="configs/kernel_modules.py",
        workerdest="../../../Test_Worker/tests/driver_tests/configs/kernel_modules.py",
        name="Download kernel_modules.py",
        doStepIf=util.Property('preparation_step_failed') != 'True'
        ))

def copy_results_for_factories(project_name):
    project = projects[project_name]

    project['factory'].addStep(steps.ShellCommand(
        command=["python3", "report_janitor.py", "initialize_factories"],
        name="Copy result files to factories",
        workdir="../../Test_Worker/tests",
        ))

def sanity_checks(project_name):
    project = projects[project_name]

    board_type = list(test_boards.keys())[0]
    power_port = list(test_boards[board_type]['power_ports'])[0]
    test_board = list(test_boards[board_type]['power_ports'][power_port])[0]

    project['factory'].addStep(steps.SetPropertyFromCommand(
        command=["pytest","-W","ignore::DeprecationWarning", "-ra",
                "test_000_login.py",
                "--power_port="+power_port,
                "--beagle="+test_boards[board_type]['power_ports'][power_port][test_board]['name']],

        workdir="../../Test_Worker/tests/driver_tests",
        name="Login to "+test_boards[board_type]['power_ports'][power_port][test_board]['name'],
        doStepIf=util.Property('preparation_step_failed') != 'True',
        hideStepIf=skipped,
        extract_fn=extract_sanitycheck_login
        ))

    ### Check for iio_generic_buffer
    project['factory'].addStep(steps.SetPropertyFromCommand(
        command=["pytest","-W","ignore::DeprecationWarning",
                "test_000_check_iio_generic_buffer.py",
                "--lg-log", "/tmp/rohm_linux_driver_tests/temp_results/",
                "--lg-env", test_boards[board_type]['power_ports'][power_port][test_board]['name']+".yaml",
                "--power_port="+power_port,
                "--beagle="+test_boards[board_type]['power_ports'][power_port][test_board]['name']],
        workdir="../../Test_Worker/tests/driver_tests",
        name="Check for iio_generic_buffer",
        doStepIf=util.Property('preparation_step_failed') != 'True',
        hideStepIf=skipped,
        extract_fn=extract_check_iio_generic_buffer
        ))

    ### Kunit test_linear_ranges test
    project['factory'].addStep(steps.SetPropertyFromCommand(command=[
        'pytest','--lg-log', "/tmp/rohm_linux_driver_tests/temp_results/",
        '--lg-env='+test_board+".yaml",
        'test_get_kunit.py',
        '--kunit_test=test_linear_ranges'],
        workdir="../../Test_Worker/tests/driver_tests/",
        extract_fn=extract_kunit_test_error,
        doStepIf=doStepIf_kunit_tests,
        hideStepIf=skipped,
        name="Kunit linear ranges test"
        ))

    ### Kunit iio_test_gts
    project['factory'].addStep(steps.SetPropertyFromCommand(
        command=['pytest','--lg-log', "/tmp/rohm_linux_driver_tests/temp_results/",
        '--lg-env='+test_board+".yaml",
        'test_get_kunit.py',
        '--kunit_test=iio_test_gts'],
        workdir="../../Test_Worker/tests/driver_tests/",
        extract_fn=extract_kunit_test_error,
        doStepIf=doStepIf_kunit_iio_gts_test,
        hideStepIf=skipped,
        name="Kunit IIO GTS test"
        ))

    project['factory'].addStep(steps.ShellCommand(
        command=["python3", "report_janitor.py", "finalize_sanitychecks"],
        workdir="../../Test_Worker/tests",
        name="Rename sanity check UART log",
        doStepIf=util.Property('sanitycheck_login_tried') == 'True',
        hideStepIf=skipped
        ))

    project['factory'].addStep(steps.ShellCommand(
        command=["pytest","-W","ignore::DeprecationWarning", "-ra",
                 "test_005_powerdown_beagle.py",
                 "--power_port="+power_port,
                 "--beagle="+test_board],
        workdir="../../Test_Worker/tests/driver_tests/",
        doStepIf=util.Property('sanitycheck_login_tried') == 'True',
        hideStepIf=skipped,
        name="Power down beagle"
        ))

def clean_local_results(project_name, branch_dir, days):
    if project_name != "linux_fast_test":
        projects[project_name]['factory'].addStep(steps.ShellCommand(
            command=["python3", "../report_janitor.py", "rm_old_results",
                    branch_dir, days],
            name="Clean local "+branch_dir+" results",
            workdir="../../Test_Worker/tests/test-results",
            doStepIf=doStepIf_git_push,
            ))

def publish_results_git(project_name, branch_dir):
    if project_name != "linux_fast_test":
        if branch_dir == "PMIC":

            projects[project_name]['factory'].addStep(steps.ShellCommand(
                command=["python3", "../report_janitor.py", "publish_results_git",
                         util.Property('timestamp'), util.Property('buildername'),
                         branch_dir, util.Property('LINUX_RESULT'),
                         util.Property('PMIC_RESULT')],
                name="Publish results to github.com",
                workdir="../../Test_Worker/tests/test-results",
                doStepIf=doStepIf_git_push,
                ))

        if branch_dir == "Sensor":
            projects[project_name]['factory'].addStep(steps.ShellCommand(
                command=["python3", "../report_janitor.py", "publish_results_git",
                         util.Property('timestamp'), util.Property('buildername'),
                         branch_dir, util.Property('LINUX_RESULT'),
                         util.Property('SENSOR_RESULT')],
                name="Publish results to github.com",
                workdir="../../Test_Worker/tests/test-results",
                doStepIf=doStepIf_git_push,
                ))

        if branch_dir == "ADDAC":
            projects[project_name]['factory'].addStep(steps.ShellCommand(
                command=["python3", "../report_janitor.py", "publish_results_git",
                         util.Property('timestamp'), util.Property('buildername'),
                         branch_dir, util.Property('LINUX_RESULT'),
                         util.Property('ADDAC_RESULT')],
                name="Publish results to github.com",
                workdir="../../Test_Worker/tests/test-results",
                doStepIf=doStepIf_git_push,
                ))

#### Git bisect helpers
def doStepIf_good_commit_write(step):
    if step.getProperty('git_bisecting') != "True":
        if step.getProperty('preparation_step_failed') == "True":
            return False
        elif ((not step.getProperty('pmic_single_test_failed') and not step.getProperty('sensor_single_test_failed')) and (step.getProperty('pmic_single_test_passed') and step.getProperty('sensor_single_test_passed'))) and step.getProperty('ADDAC_RESULT') == 'PASSED':
            return True
        else:
            return False
    else:
        return False

def extract_git_get_current_commit(rc, stdout, stderr):
    return {'current_git_commit':stdout}

def save_good_commit(project_name):
    project = projects[project_name]

    project['factory'].addStep(steps.SetPropertyFromCommand(
        command=["git", "rev-parse", "HEAD"],
        workdir="build",
        name= "Get commit hash for git bisect good",
        extract_fn=extract_git_get_current_commit,
        doStepIf=doStepIf_good_commit_write
        ))

    project['factory'].addStep(steps.ShellCommand(
        command=["python3", "bisect_good_commit.py", "write", project['name'], util.Property('branch'), util.Property('current_git_commit')],
        name="Save commit hash to file",
        workdir="../../Test_Worker/tests",
        doStepIf=doStepIf_good_commit_write
        ))

def doStepIf_git_bisect_start(step):
    if not step.getProperty('git_bisecting'):
        if step.getProperty('preparation_step_failed') == "True":
            return True
        elif step.getProperty('pmic_single_test_failed') == "True" or step.getProperty('sensor_single_test_failed') == "True" or step.getProperty('addac_single_test_failed') == "True":
            return True
        elif step.getProperty('single_login_failed') == "True":
            if step.getProperty('single_login_passed') == "True":
                return False
            else:
                return True
        else:
            return False
    else:
        return False

def doStepIf_git_bisect_good(step):
    if step.getProperty('git_bisecting') == "True":
        if step.getProperty('preparation_step_failed') == "True":
            return False
        elif (not step.getProperty('pmic_single_test_failed') and (step.getProperty('pmic_single_test_passed') == "True")) and (not step.getProperty('sensor_single_test_failed') and (step.getProperty('sensor_single_test_passed') == "True")) and (not step.getProperty('addac_single_test_failed') and (step.getProperty('addac_single_test_passed') == "True")) and step.getProperty('LINUX_RESULT') == "PASSED":
            if step.getProperty('single_login_failed') == "True":
                return False
            else:
                return True
        else:
            return False
    else:
        return False

def doStepIf_git_bisect_bad(step):
    if step.getProperty('preparation_step_failed') == "True":
        return True
    elif step.getProperty('pmic_single_test_failed') == "True" or step.getProperty('sensor_single_test_failed') == "True" or step.getProperty('addac_single_test_failed') == "True":
        return True
    elif step.getProperty('single_login_failed') == "True":
        if step.getProperty('single_login_passed') == "True":
            return False
        else:
            return True
    else:
        return False

def doStepIf_git_bisect_good_next(step):
    if (step.getProperty('git_bisecting') == "True" and step.getProperty('linux_next_bisect_started') == "True"):
        if step.getProperty('preparation_step_failed') == "True":
            return False
        elif (not step.getProperty('pmic_single_test_failed') and (step.getProperty('pmic_single_test_passed') == "True")) and (not step.getProperty('sensor_single_test_failed') and (step.getProperty('sensor_single_test_passed') == "True")) and (not step.getProperty('addac_single_test_failed') and (step.getProperty('addac_single_test_passed') == "True")) and step.getProperty('LINUX_RESULT') == "PASSED":
            if step.getProperty('single_login_failed') == "True":
                return False
            else:
                return True
        else:
            return False
    else:
        return False

def doStepIf_git_bisect_bad_next(step):
    if step.getProperty('linux_next_bisect_started') == "True": #This might break linux next bisecting, causing loop, if next-stable is bad
        if step.getProperty('preparation_step_failed') == "True":
            return True
        elif step.getProperty('pmic_single_test_failed') == "True" or step.getProperty('sensor_single_test_failed') == "True" or step.getProperty('addac_single_test_failed') == "True":
            return True
        elif step.getProperty('single_login_failed') == "True":
            if step.getProperty('single_login_passed') == "True":
                return False
            else:
                return True
        else:
            return False
    else:
        return False

def doStepIf_git_bisect_trigger(step):
    if step.getProperty('git_bisect_state') == 'failed':
        return False
    elif step.getProperty('git_bisect_state') == 'success':
        return False
    elif step.getProperty('git_bisect_state') == 'cannot_start':
        return False
    elif step.getProperty('git_bisect_state') == 'running':
        return True
    elif step.getProperty('preparation_step_failed') == "True":
        return True
    elif step.getProperty('pmic_single_test_failed') == "True" or step.getProperty('sensor_single_test_failed') == "True":
        return True
    elif step.getProperty('single_login_failed') == "True":
        if step.getProperty('single_login_passed') == "True":
            return False
        else:
            return True
    else:
        return False

def doStepIf_git_bisect_trigger_next(step):
    if step.getProperty('git_bisect_state') == 'failed':
        return False
    elif step.getProperty('git_bisect_state') == 'success':
        return False
    elif step.getProperty('linux_next_bisect_started') == 'True':
        if step.getProperty('git_bisect_state') == 'cannot_start':
            return False
        else:
            return True
    elif step.getProperty('git_bisect_state') == 'running':
        return True
    elif step.getProperty('preparation_step_failed') == "True":
        return True
    elif step.getProperty('pmic_single_test_failed') == "True" or step.getProperty('sensor_single_test_failed') == "True" or step.getProperty('addac_single_test_failed') == "True":
        return True
    elif step.getProperty('single_login_failed') == "True":
        if step.getProperty('single_login_passed') == "True":
            return False
        else:
            return True
    else:
        return False

def doStepIf_git_bisect_report(step):
    if step.getProperty('git_bisect_state') == 'success':
        return True
    elif step.getProperty('git_bisect_state') == 'cannot_start':
        return True
    elif step.getProperty('git_bisect_state') == 'failed':
        return True
    else:
        return False

def doStepIf_git_bisect_report_next(step):
    if step.getProperty('linux_next_bisect_started') == 'True':
        if step.getProperty('git_bisect_state') == 'success':
            return True
        elif step.getProperty('git_bisect_state') == 'cannot_start':
            return True
        elif step.getProperty('git_bisect_state') == 'failed':
            return True
        else:
            return False
    else:
        return False

def extract_fn_read_good_commit(rc, stdout, stderr):
    if rc == 0:
        stdout = stdout.split('\n')
        return {'good_commit':stdout[0]}
    elif rc != 0:
        return {'no_good_commmit':True, 'no_good_commit_reason':stdout}

def extract_git_bisect_output(rc, stdout, stderr):
    if rc != 0:
        return {'git_bisecting': "False", 'git_bisect_failed':True, 'git_bisect_output':stdout, 'git_bisect_state':'failed'}
    elif rc == 0:
        # Git bisect needs atleast 1 good and bad commit for the command to start returning commits to test
        if (('waiting for both good and bad commits' in stdout) or ('waiting for bad commit' in stdout) or ('waiting for good commit' in stdout)):
            return {'git_bisecting': "False", 'git_bisect_output':stdout, 'git_bisect_state': 'cannot_start'}
        # '...revisions left to test aftert this....' is a printed when bisect is running and 'git bisect good/bad' is given
        elif 'revisions left to test after this' in stdout:
            return {'git_bisecting': "True" , 'git_bisect_output':stdout, 'git_bisect_state': 'running'}
        elif 'revision left to test after this' in stdout:
            return {'git_bisecting': "True" , 'git_bisect_output':stdout, 'git_bisect_state': 'running'}
        elif 'a merge base must be tested' in stdout:
            return {'git_bisecting': "True" , 'git_bisect_output':stdout, 'git_bisect_state': 'running'}
        # '...is the first bad commit' is printed after final 'git bisect good/bad'
        elif 'is the first bad commit' in stdout:
            return {'git_bisecting': "False", 'git_bisect_output':stdout, 'git_bisect_state': 'success'}
        else:
            return {'git_bisect_wtf_stdout': stdout, 'git_bisect_wtf_rc':rc,'git_bisect_wtf_stder':stderr, 'git_bisect_output':stdout, 'git_bisect_state':'failed'}
#### /Git bisect helpers

def dashboard_bisect_step(report_condition):
    """Adds the bisect state/result to the run published to the dashboard."""
    def condition(step):
        return (config.ENABLE_DASHBOARD_PUBLISH
                and bool(step.getProperty('dashboard_run_id'))
                and report_condition(step))

    return steps.ShellCommand(
        command=["python3", "report_janitor.py", "dash_bisect", config.DASHBOARD_REPO_DIR,
                 util.Property("dashboard_run_id", default=""),
                 util.Property("git_bisect_state", default=""),
                 util.Property("git_bisect_output", default=""),
                 util.Property("good_commit", default=""),
                 util.Interpolate("%(prop:builddir)s/build")],
        name="Report git bisect results to the dashboard",
        workdir="../../Test_Worker/tests",
        doStepIf=condition,
        hideStepIf=skipped,
        flunkOnFailure=False,
        haltOnFailure=False,
        warnOnFailure=True
    )

def git_bisect(project_name):
    project = projects[project_name]

    if project_name == 'linux-next':
        project['factory'].addStep(steps.ShellCommand(
            command=['git','bisect','start'],
            workdir="build",
            name="Git bisect: start",
            doStepIf=doStepIf_git_bisect_start,
            hideStepIf=skipped
            ))

        project['factory'].addStep(steps.ShellCommand(
            command=['git','bisect','bad'],
            workdir="build",
            name="Git bisect start: bad",
            doStepIf=doStepIf_git_bisect_start,
            hideStepIf=skipped
            ))

        project['factory'].addStep(steps.ShellCommand(
            command=["git", "checkout", "stable"],
            workdir="build",
            name= "Checkout next/stable branch",
            doStepIf=doStepIf_git_bisect_start,
            hideStepIf=skipped
            ))

        project['factory'].addStep(steps.SetPropertyFromCommand(
            command=['git','bisect','good'],
            workdir="build",
            name="Git bisect: good",
            extract_fn=extract_git_bisect_output,
            doStepIf=doStepIf_git_bisect_good_next,
            hideStepIf=skipped
            ))

        project['factory'].addStep(steps.SetPropertyFromCommand(
            command=['git','bisect','bad'],
            workdir="build",
            name="Git bisect: bad",
            extract_fn=extract_git_bisect_output,
            doStepIf=doStepIf_git_bisect_bad_next,
            hideStepIf=skipped
            ))

        project['factory'].addStep(steps.SetProperty(
            name="Start git bisecting",
            property="git_bisecting",
            value="True",
            doStepIf=doStepIf_git_bisect_start,
            hideStepIf=skipped
            ))

        project['factory'].addStep(steps.Trigger(
            schedulerNames=['git_bisect_'+project['scheduler_name']],
            updateSourceStamp=True,
            name="Trigger building next/stable",
            set_properties= {
                'linux_next_bisect_started':'True',
                'git_bisecting':'True',
                'git_bisect_state':'running',
                'commit-description':util.Property('commit-description'),
                'timestamped_dir':util.Property('timestamped_dir'),
                'timestamp':util.Property('timestamp'),
                'dashboard_run_id':util.Property('dashboard_run_id', default=''),
                'good_commit':util.Property('good_commit', default=''),
                'RESULT':'FAILED',
                'LINUX_RESULT':util.Property('LINUX_RESULT'),
                'PMIC_RESULT':util.Property('PMIC_RESULT'),
                'SENSOR_RESULT':util.Property('SENSOR_RESULT'),
                'ADDAC_RESULT':util.Property('ADDAC_RESULT'),
                },
            doStepIf=doStepIf_git_bisect_trigger_next,
            hideStepIf=skipped
            ))


        project['factory'].addStep(steps.ShellCommand(
            command=["python3", "report_janitor.py", "bisect_result",
                     util.Property('timestamp'),
                     project['builderNames'][0],
                     util.Property("git_bisect_output"),
                     util.Property("git_bisect_state"),
                     "PMIC",
                     "Sensor",
                     "ADDAC"
                     ],
            name="Report git bisect results",
            workdir="../../Test_Worker/tests",
            doStepIf=doStepIf_git_bisect_report_next,
            hideStepIf=skipped
            ))

        project['factory'].addStep(dashboard_bisect_step(doStepIf_git_bisect_report_next))

        project['factory'].addStep(steps.ShellCommand(
            command=["git", "bisect", "reset"],
            name="Git bisect reset",
            workdir="build",
            doStepIf=doStepIf_git_bisect_report_next,
            hideStepIf=skipped
            ))

    elif project_name != 'linux-next' and project_name != 'linux_stable' and project_name != 'linux_fast_test':
        project['factory'].addStep(steps.ShellCommand(
            command=['git','bisect','start'],
            workdir="build",
            name="Git bisect: start",
            doStepIf=doStepIf_git_bisect_start,
            hideStepIf=skipped
            ))

        project['factory'].addStep(steps.SetPropertyFromCommand(
            command=["python3", "bisect_good_commit.py", "read", project['name'], util.Property('branch')],
            name="Get good commit hash from file",
            workdir="../../Test_Worker/tests",
            doStepIf=doStepIf_git_bisect_start,
            hideStepIf=skipped,
            extract_fn=extract_fn_read_good_commit
            ))

        project['factory'].addStep(steps.SetPropertyFromCommand(
            command=['git','bisect','good', util.Property('good_commit')],
            workdir="build",
            name="Git bisect: start good",
            extract_fn=extract_git_bisect_output,
            doStepIf=doStepIf_git_bisect_start,
            hideStepIf=skipped
            ))

        project['factory'].addStep(steps.SetPropertyFromCommand(
            command=['git','bisect','good'],
            workdir="build",
            name="Git bisect: good",
            extract_fn=extract_git_bisect_output,
            doStepIf=doStepIf_git_bisect_good,
            hideStepIf=skipped
            ))

        project['factory'].addStep(steps.SetPropertyFromCommand(
            command=['git','bisect','bad'],
            workdir="build",
            name="Git bisect: bad",
            extract_fn=extract_git_bisect_output,
            doStepIf=doStepIf_git_bisect_bad,
            hideStepIf=skipped
            ))

        project['factory'].addStep(steps.Trigger(
            schedulerNames=['git_bisect_'+project['scheduler_name']],
            updateSourceStamp=True,
            name="Trigger git bisect",
            set_properties= {
                'git_bisecting':'True',
                'git_bisect_state':'running',
                'commit-description':util.Property('commit-description'),
                'timestamped_dir':util.Property('timestamped_dir'),
                'timestamp':util.Property('timestamp'),
                'dashboard_run_id':util.Property('dashboard_run_id', default=''),
                'good_commit':util.Property('good_commit', default=''),
                'RESULT':'FAILED',
                'LINUX_RESULT':util.Property('LINUX_RESULT'),
                'PMIC_RESULT':util.Property('PMIC_RESULT'),
                'SENSOR_RESULT':util.Property('SENSOR_RESULT'),
                },
            doStepIf=doStepIf_git_bisect_trigger,
            hideStepIf=skipped
            ))

        project['factory'].addStep(steps.ShellCommand(
            command=["python3", "report_janitor.py", "bisect_result",
                     util.Property('timestamp'),
                     project['builderNames'][0],
                     util.Property("git_bisect_output"),
                     util.Property("git_bisect_state"),
                     "PMIC",
                     "Sensor"
                     ],
            name="Report git bisect results",
            workdir="../../Test_Worker/tests",
            doStepIf=doStepIf_git_bisect_report,
            hideStepIf=skipped
            ))

        project['factory'].addStep(dashboard_bisect_step(doStepIf_git_bisect_report))

        project['factory'].addStep(steps.ShellCommand(
            command=["git", "bisect", "reset"],
            name="Git bisect reset",
            workdir="build",
            doStepIf=doStepIf_git_bisect_report,
            hideStepIf=skipped
            ))

def extract_get_factory_properties(rc, stdout, stderr):
    extracted_factory_properties = {}
    lines = stdout.split('\n')
    for line in lines:
        prop = line.split('=',2)
        prop_key = prop[0]
        prop_val = prop[-1]
        prop_val = prop_val.split('\n',1)
        prop_val = prop_val[0]
        extracted_factory_properties[str(prop_key)] = str(prop_val)
    return extracted_factory_properties

def get_factory_properties(project_name):
    project = projects[project_name]

    project['factory'].addStep(steps.SetPropertyFromCommand(
        command = ['python3', 'report_janitor.py', 'read_factory_properties'],
        workdir = '../../Test_Worker/tests',
        extract_fn = extract_get_factory_properties
        ))

def set_factory_result_properties(project_name):
    project = projects[project_name]

    project['factory'].addStep(steps.SetProperty(
        name="Kernel build / preparation: FAILED",
        property="LINUX_RESULT",
        value="FAILED",
        doStepIf=doStepIf_setProperty_LINUX_RESULT_FAILED,
        hideStepIf=skipped
        ))

    project['factory'].addStep(steps.SetProperty(
        name="Kernel build / preparation: PASSED",
        property="LINUX_RESULT",
        value="PASSED",
        doStepIf=doStepIf_setProperty_LINUX_RESULT_PASSED,
        hideStepIf=skipped
        ))
    project['factory'].addStep(steps.SetProperty(
        name="Sensor Tests: FAILED",
        property="SENSOR_RESULT",
        value="FAILED",
        doStepIf=doStepIf_setProperty_SENSOR_RESULT_FAILED,
        hideStepIf=skipped
        ))

    project['factory'].addStep(steps.SetProperty(
        name="Sensor Tests: PASSED",
        property="SENSOR_RESULT",
        value="PASSED",
        doStepIf=doStepIf_setProperty_SENSOR_RESULT_PASSED,
        hideStepIf=skipped
        ))
    project['factory'].addStep(steps.SetProperty(
        name="PMIC Tests: FAILED",
        property="PMIC_RESULT",
        value="FAILED",
        doStepIf=doStepIf_setProperty_PMIC_RESULT_FAILED,
        hideStepIf=skipped
        ))

    project['factory'].addStep(steps.SetProperty(
        name="PMIC Tests: PASSED",
        property="PMIC_RESULT",
        value="PASSED",
        doStepIf=doStepIf_setProperty_PMIC_RESULT_PASSED,
        hideStepIf=skipped
        ))
    project['factory'].addStep(steps.SetProperty(
        name="ADDAC Tests: FAILED",
        property="ADDAC_RESULT",
        value="FAILED",
        doStepIf=doStepIf_setProperty_ADDAC_RESULT_FAILED,
        hideStepIf=skipped
        ))

    project['factory'].addStep(steps.SetProperty(
        name="ADDAC Tests: PASSED",
        property="ADDAC_RESULT",
        value="PASSED",
        doStepIf=doStepIf_setProperty_ADDAC_RESULT_PASSED,
        hideStepIf=skipped
        ))


def extract_dashboard_run_id(rc, stdout, stderr):
    for line in stdout.splitlines():
        if line.startswith('dashboard_run_id='):
            return {'dashboard_run_id': line.split('=', 1)[1].strip()}
    return {}

def publish_to_dashboard(project_name):
    project = projects[project_name]
    props = ['kernel_build_failed', 'overlay_merger_build_failed',
             'chipselect_spi0_dtbo_build_failed', 'boneblack_dts_failed',
             'sanitycheck_login_failed', 'sanitycheck_login_tried',
             'iio_generic_buffer_found']

    project['factory'].addStep(steps.SetPropertyFromCommand(
        command=["python3", "report_janitor.py", "dash_publish",
                 config.DASHBOARD_REPO_DIR, dashboard_catalog()] +
                [util.Interpolate(p + '=%(prop:' + p + ':-)s') for p in props],
        workdir="../../Test_Worker/tests",
        name="Publish results to the dashboard",
        extract_fn=extract_dashboard_run_id,
        # a dashboard problem must not fail the test build, only warn
        flunkOnFailure=False,
        haltOnFailure=False,
        warnOnFailure=True,
        hideStepIf=skipped,
        doStepIf=dashboard_publish_enabled
        ))

def build_deploy_kernel(project_name):
    ### Build and deploy
    build_kernel_arm32(project_name)
    copy_kernel_binaries_to_tftpboot(project_name)
    update_test_kernel_modules(project_name)
    build_overlay_merger(project_name)
    copy_overlay_merger_to_nfs(project_name)
    build_chipselect_spi0_dtbo(project_name)
    copy_chipselect_to_nfs(project_name)

    get_timestamp(project_name)
    download_test_boards(project_name)
    ### Sanitychecks
    sanity_checks(project_name)
    ### Prepare and trigger
    copy_results_for_factories(project_name)
    trigger_test_factories(project_name)
    get_factory_properties(project_name)
    set_factory_result_properties(project_name)
    publish_to_dashboard(project_name)

    if config.ENABLE_GIT_BISECT:
        save_good_commit(project_name)
        git_bisect(project_name)

    if not config.ENABLE_LOCALHOST:
        clean_local_results(project_name, 'Sensor', 30)
        clean_local_results(project_name, 'PMIC', 30)
        clean_local_results(project_name, 'ADDAC', 30)
        if config.ENABLE_RESULT_PUBLISH:
            publish_results_git(project_name, 'Sensor')
            publish_results_git(project_name, 'PMIC')
            publish_results_git(project_name, 'ADDAC')

for project_name in projects:
    if not config.ENABLE_LOCALHOST:
        if project_name != "linux_local_test":
            build_deploy_kernel(project_name)
    else:
        if project_name == "linux_local_test":
            build_deploy_kernel(project_name)
