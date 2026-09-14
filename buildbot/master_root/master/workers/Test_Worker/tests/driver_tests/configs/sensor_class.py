from dataclasses import dataclass, field
import pytest
from time import sleep
import sys
import os
import copy
import math
import numbers

from iio_helpers import iio_sysfs_read_attribute, iio_sysfs_write_attribute
from test_class_helpers import bitshift_index_by_bitmask, escape_path, pc_to_int, frequency_to_ns, combine_bytes, twos_complement
sys.path.append(os.path.abspath("."))

@dataclass
class sensor:
    board: dict

    g_force: int = 9.80665      #Standard gravitational acceleration, Used to calculate m/s²
    halved_16bit: int = 32768   #This is halved 16 bit used to calculate the multiplier to get a G out of register value
                                # G with scale +-2G => register_value *( 2/32768 ) = G, G * g_force = ms/²

    result: dict = field(default_factory=lambda: {
    'type':         'Sensor',
    'result_dir':   'sensor',
    'stage':        None,
    'product':      None,
    'return':       [],
    'expect':       [],
    })

    def config_validate_default(self, name: str):
        self.result["stage"] = "config_validate_default"
        self.result["product_name"] = name
        self.result["expect_product_name"] = self.board.data["name"]

        return self.result

    def config_validate_i2c(self):
        self.result["stage"] = "config_validate_i2c"
        self.result["i2c_bus_type"] = type(self.board.data["i2c"]["bus"])
        self.result["i2c_address_type"] = type(self.board.data["i2c"]["address"])

        return self.result

    def find_iio_device_files(self, command):
        stdout, stderr, returncode = command.run("grep -RIn "+self.board.data['iio_device']['name']+" /sys/bus/iio/devices/*/name | sed 's![^/]*$!!'")
        x = 0
        for line in stdout:
            if "iio:" in line:
                correct_path_line = x
            x = x+1

        path = stdout[correct_path_line]
        path = escape_path(path)

        return path

                                                            ### tolerance  = +/- #%
    def test_sampling_frequency_match_timestamp(self, command, frequency, watermark, count=2, tolerance=2):
        self.result['return'] =[]
        self.result['return_diff'] = []
        self.result['stage'] = 'test_sampling_frequency_match_timestamp'
        self.result['sampling_frequency'] = frequency
        self.result['expect'] = 'range'
        self.result['tolerance'] = tolerance

        frequency_ns = frequency_to_ns(frequency)
        self.result['expect_perfect'] = frequency_ns
        self.result['expect_perfect'] = 0

#        high_limit =(frequency_ns * pc_to_int(tolerance)) + frequency_ns
#        high_limit = frequency_ns + 5000000
#        self.result['expect_high']= high_limit
        self.result['expect_high']= 6000000

#        low_limit = ((frequency_ns * pc_to_int(tolerance)) * -1) + frequency_ns
#        low_limit = frequency_ns - 5000000
#        self.result['expect_low'] = low_limit
        self.result['expect_low'] = -18000000

        self.set_sampling_frequency_driver(frequency, command)

        timestamps = self.read_timestamps(command, count = count, watermark = watermark)

        for x in range(1,(len(timestamps))):
            ts_interval = (int(timestamps[x]) - int(timestamps[x-1]))
            ts_diff = ts_interval - frequency_ns
            self.result['return'].append(ts_diff)
            self.result['return_diff'].append(ts_diff)

        return self.result

    def set_watermark(self, command, watermark):
        path = self.find_iio_device_files(command)
        stoud, stderr, returncode = command.run("echo "+str(watermark)+" > "+path+"/buffer0/watermark")

    def set_sampling_frequency_driver(self, frequency, command):
        frequency = str(frequency)
        path = self.find_iio_device_files(command)
        stdout, stderr, returncode = command.run("echo "+frequency+" > "+path+"/in_accel_sampling_frequency")

    def enable_all_accel_channels(self, command):
        path = self.find_iio_device_files(command)
        stdout, stderr, returncode = command.run("echo 1 > "+path+"/scan_elements/in_accel_x_en")
        stdout, stderr, returncode = command.run("echo 1 > "+path+"/scan_elements/in_accel_y_en")
        stdout, stderr, returncode = command.run("echo 1 > "+path+"/scan_elements/in_accel_z_en")
        stdout, stderr, returncode = command.run("echo 1 > "+path+"/scan_elements/in_timestamp_en")

    def enable_single_xyz_channel(self, command, xyz):
        path = self.find_iio_device_files(command)
        self.disable_all_channels(command)
        stdout, stderr, returncode = command.run("echo 1 > "+path+"/scan_elements/in_accel_"+xyz+"_en")


    def disable_all_channels(self, command):
        path = self.find_iio_device_files(command)
        stdout, stderr, returncode = command.run("echo 0 > "+path+"/scan_elements/in_accel_x_en")
        stdout, stderr, returncode = command.run("echo 0 > "+path+"/scan_elements/in_accel_y_en")
        stdout, stderr, returncode = command.run("echo 0 > "+path+"/scan_elements/in_accel_z_en")
        stdout, stderr, returncode = command.run("echo 0 > "+path+"/scan_elements/in_timestamp_en")

    def read_timestamps(self, command, watermark=0, count=1):
        self.enable_all_accel_channels(command)
        count_str = str(count)
        stdout = self.read_enabled_channels(command, watermark=watermark, count=count_str)
        timestamps = self.extract_timestamp_iio_generic_buffer(stdout)

        return timestamps

    def extract_timestamp_iio_generic_buffer(self, stdout):
        split_lines = []
        timestamps = []
        for x in range(0, len(stdout)):
            split_lines.append(stdout[x].split())
        for x in range(0, len(split_lines)):
            try:
                ts = int(split_lines[x][-1])
                if ts > 10:
                    timestamps.append(split_lines[x][-1])
            except ValueError:
                continue

        return timestamps

    def read_enabled_channels(self, command, count=1, watermark=0):
        count = str(count)
        stdout, stderr, returncode = command.run("/./iio_generic_buffer -c "+count+" -g -n "+self.board.data['iio_device']['name'])
        if watermark != 0:
            watermark = str(watermark+1)
            stdout, stderr, returncode = command.run("/./iio_generic_buffer -c "+count+" -g -l "+watermark+" -n "+self.board.data['iio_device']['name'])

        return stdout

    def init_test_gscale(self, command, test_type, axis):
        self.result['product'] = self.board.data['name']
        self.result['stage'] = 'gscale_'+test_type
        self.result['expect'] = 'range'
        self.result['driver_signed'] = []
        self.result['register_signed'] = []
        self.result['gscale'] = []
        self.result['gscale_multiplier'] = []

        self.enable_single_xyz_channel(command, axis)

        return self.result

    def _raw_g_tolerance(self, g_tolerance, scale):
        regval = g_tolerance / (scale / self.halved_16bit)
        return regval

    def test_gscale(self, command, axis, test_type='raw_match', tolerance=10, g_tolerance=0.1, append_results=False):
        ### This test turns raw values to signed values, so that close to 0 values
        ### do not jump to something like 30 000
        if append_results == False:
            self.result['product'] = self.board.data['name']
            self.result['stage'] = 'gscale_'+test_type
            self.result['expect'] = 'range'
            self.result['expect_high'] = []
            self.result['expect_low'] = []
            self.result['expect_perfect'] = []
            self.result['gscale'] = []
            self.result['gscale_multiplier'] = []
            self.result['axis'] = []
            self.result['return_diff'] = []
            self.result['tolerance'] = []
        bits = self.board.data['settings']['axis']['reg_bits']

        self.enable_single_xyz_channel(command, axis)

        x = 0
        # uses len() for case when more channel read results are appended to same result{}
        y = len(self.result['expect_perfect'])
        last_raw = None
        for value in self.board.data['settings']['gsel']['list_values']:
            if test_type != 'raw_scale':
                self.result['axis'].append(axis)
                self.result['gscale'].append(self.board.data['settings']['gsel']['list_g_ranges'][x])
                self.result['gscale_multiplier'].append(self.board.data['settings']['gsel']['list_values'][x])
            self.write_in_accel_scale(value, command)


            regval_tolerance = self._raw_g_tolerance(g_tolerance, self.board.data['settings']['gsel']['list_g_ranges'][x])

            if test_type == 'raw_match':
                self.result['return'].append(self.driver_read_raw_xyz(command, axis))

                self.result['tolerance'].append(g_tolerance)

                self.result['expect_perfect'].append(twos_complement(self.reg_read_raw_xyz(command, axis), bits))
                low_limit = self.result['expect_perfect'][y] - regval_tolerance
                high_limit = self.result['expect_perfect'][y] + regval_tolerance

                self.result['return_diff'].append(self.result['return'][y] - self.result['expect_perfect'][y])

            elif test_type == 'raw_scale':

                if last_raw != None:
                    self.result['axis'].append(axis)
                    self.result['gscale'].append(self.board.data['settings']['gsel']['list_g_ranges'][x])
                    self.result['gscale_multiplier'].append(self.board.data['settings']['gsel']['list_values'][x])

                    divider = self.board.data['settings']['gsel']['list_g_ranges'][x] / self.board.data['settings']['gsel']['list_g_ranges'][x-1]
                    print(divider)

                    self.result['tolerance'].append(tolerance)
                    self.result['expect_perfect'].append(last_raw / divider)
                    self.result['return'].append(self.driver_read_raw_xyz(command, axis))

                    low_limit = round((self.result['expect_perfect'][y-1] - tolerance), 6)
                    high_limit = round((self.result['expect_perfect'][y-1] + tolerance), 6)
                    self.result['expect_high'].append(high_limit)
                    self.result['expect_low'].append(low_limit)
                    self.result['return_diff'].append(self.result['return'][y-1] - self.result['expect_perfect'][y-1])

                last_raw = copy.copy(self.driver_read_raw_xyz(command, axis))

            elif test_type == 'ms2_match':
                self.result['return'].append(self.driver_read_ms2_xyz(command, axis))
                reg_val = twos_complement(self.reg_read_raw_xyz(command, axis), bits)

                self.result['tolerance'].append(tolerance)
                self.result['expect_perfect'].append(round((reg_val * self.board.data['settings']['gsel']['list_values'][x]), 6))
                low_limit = round((self.result['expect_perfect'][y] - tolerance), 6)
                high_limit = round((self.result['expect_perfect'][y] + tolerance), 6)

                self.result['return_diff'].append(round((self.result['return'][y] - self.result['expect_perfect'][y]), 6))

            if test_type != 'raw_scale':
                self.result['expect_high'].append(high_limit)
                self.result['expect_low'].append(low_limit)
            y = y + 1
            x = x + 1

        return self.result

    def test_gsel(self, scale, command):
        self.result['stage'] = 'test_gsel'
        self.result['expect'] = scale
        self.result['product'] = self.board.data['name']

        self.write_in_accel_scale(scale, command)
        gsel_index = self._i2c_to_gsel_index(command)
        self.result['return'] = self.board.data['settings']['gsel']['list_values'][gsel_index]

        return self.result

    def write_in_accel_scale(self, scale, command):
        scale = str(scale)
        path = self.find_iio_device_files(command)
        stdout, stderr, returncode = command.run("echo "+scale+" > "+path+"in_accel_scale")

        return returncode

    def _i2c_to_gsel_index(self, command):
        stdout, stderr, returncode = command.run("i2cget -f -y "+str(self.board.data['i2c']['bus'])+" "+str(self.board.data['i2c']['address'])+" "+str(self.board.data['settings']['gsel']['reg_address']))

        i2creturn = int(stdout[0],0)
        unmasked_return = i2creturn & self.board.data['settings']['gsel']['reg_bitmask']
        index = bitshift_index_by_bitmask(self.board.data['settings']['gsel']['reg_bitmask'], unmasked_return)

        return index

    def driver_read_raw_xyz(self, command, xyz):
        path = self.find_iio_device_files(command)
        self.disable_all_channels(command)
        self.enable_single_xyz_channel(command, xyz)
        stdout, stderr, returncode = command.run("cat "+path+"in_accel_"+xyz+"_raw")
        value = int(stdout[0])

        return value

    def reg_read_raw_xyz(self, command, xyz):
        if self.board.data['settings']['axis']['reg_bits'] == 16:
            return self._reg_read_xyz_16bit(command, xyz)

    def _reg_read_xyz_16bit(self, command, xyz):
        stdout, stderr, returncode = command.run("i2cget -f -y "+str(self.board.data['i2c']['bus'])+" "+str(self.board.data['i2c']['address'])+" "+str(self.board.data['settings']['axis']['regs'][xyz]['low_reg'])+" w")
        raw_xyz = int(stdout[0], 0)

        return raw_xyz

    def driver_read_ms2_xyz(self, command, xyz):
        self.set_watermark(command, 1)
        self.enable_single_xyz_channel(command, xyz)
        xyz_value = self.read_enabled_channels(command)
        for x in range(len(xyz_value)):
            try:
                xyz_value = float(xyz_value[x])
                return xyz_value
            except ValueError:
                continue

        return None

    def try_read_attribute_range(self, command, dev: str, attr: str,
                                 low: float, high: float):
        self.result["stage"] = "try_read_attribute_range"
        self.result["expect"] = "range"
        self.result["expect_low"] = low
        self.result["expect_high"] = high
        self.result["return"] = float("nan")

        value = iio_sysfs_read_attribute(command, dev, attr)
        if value == None:
            return self.result

        print(f"value: {value}")
        self.result["return"] = value

        return self.result

    def try_write_attribute(self, command, dev: str, attr: str, value: float):
        self.result["stage"] = "test_write_attribute"
        self.result["expect"] = True
        self.result["return"] = False

        # 1) Read initial value
        x = iio_sysfs_read_attribute(command, dev, attr)
        if x == None:
            return self.result

        # 2) Try setting attribute
        if not iio_sysfs_write_attribute(command, dev, attr, value):
            return self.result
        self.result["return"] = True

        # 3) Reset attribute
        iio_sysfs_write_attribute(command, dev, attr, x)

        print(f"{attr}: {value}")
        return self.result

    def try_write_attribute_gts(self, command, dev: str, value: float,
                                write_attr: str, second_attr: str,
                                third_attr: str):
        self.result["stage"] = "try_write_attribute_gts"
        self.result["expect"] = "meow"
        self.result["return"] = "quack"

        # 1) Read initial values
        write = iio_sysfs_read_attribute(command, dev, write_attr)
        second = iio_sysfs_read_attribute(command, dev, second_attr)
        third = iio_sysfs_read_attribute(command, dev, third_attr)
        if write == None or second == None or third == None:
            return self.result

        ratio = write * second * third
        self.result["expect"] = ratio

        print(f"write:  {write}")
        print(f"second: {second}")
        print(f"third:  {third}")
        print(f"ratio:  {ratio}")

        # 2) Modify writable attribute
        if not iio_sysfs_write_attribute(command, dev, write_attr, value):
            return self.result

        # 3) Read updated values
        write_old = write
        write = iio_sysfs_read_attribute(command, dev, write_attr)
        second = iio_sysfs_read_attribute(command, dev, second_attr)
        third = iio_sysfs_read_attribute(command, dev, third_attr)
        if write == None or second == None or third == None:
            return self.result

        ratio = write * second * third
        self.result["return"] = ratio

        print(f"write:  {write}")
        print(f"second: {second}")
        print(f"third:  {third}")
        print(f"ratio:  {ratio}")

        # 4) Reset writable attribute
        iio_sysfs_write_attribute(command, dev, write_attr, write_old)

        return self.result

    def try_write_attribute_scale(self, command, dev: str, value: float,
                                  write_scale_attr: str, time_attr: str,
                                  gain_attr: str, scale_attr: str):
        self.result["stage"] = "try_write_attribute_scale"
        self.result["expect"] = "meow"
        self.result["return"] = "quack"

        # 1) Read initial values
        time = iio_sysfs_read_attribute(command, dev, time_attr)
        gain = iio_sysfs_read_attribute(command, dev, gain_attr)
        scale = iio_sysfs_read_attribute(command, dev, scale_attr)
        if time == None or gain == None or scale == None:
            return self.result

        self.result["expect"] = [time, gain, scale]
        print(f"time:  {time}")
        print(f"gain:  {gain}")
        print(f"scale: {scale}")

        # 2) Modify scale
        if not iio_sysfs_write_attribute(command, dev, write_scale_attr, value):
            return self.result

        # 3) Read updated values
        old_scale = scale
        time = iio_sysfs_read_attribute(command, dev, time_attr)
        gain = iio_sysfs_read_attribute(command, dev, gain_attr)
        scale = iio_sysfs_read_attribute(command, dev, scale_attr)
        if time == None or gain == None or scale == None:
            return self.result

        self.result["return"] = [time, gain, scale]
        print(f"time:  {time}")
        print(f"gain:  {gain}")
        print(f"scale: {scale}")

        # 4) Reset scale
        iio_sysfs_write_attribute(command, dev, write_scale_attr, old_scale)

        return self.result
