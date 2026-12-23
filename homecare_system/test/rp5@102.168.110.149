# -*- coding: utf-8 -*-

import gpiod
import time
import threading

DIR_PIN = 17
STEP_PIN = 27
ENABLE_PIN = 22

chip = gpiod.Chip(
    'pinctrl-rp1',
    gpiod.Chip.OPEN_BY_LABEL
)

dir_line = chip.get_line(DIR_PIN)
step_line = chip.get_line(STEP_PIN)
enable_line = chip.get_line(ENABLE_PIN)

dir_line.request(
    consumer="dir",
    type=gpiod.LINE_REQ_DIR_OUT,
    default_vals=[0]
)

step_line.request(
    consumer="step",
    type=gpiod.LINE_REQ_DIR_OUT,
    default_vals=[0]
)

enable_line.request(
    consumer="enable",
    type=gpiod.LINE_REQ_DIR_OUT,
    default_vals=[1]
)

motor_running = False
motor_thread = None


def step_motor():
    while motor_running:
        step_line.set_value(1)
        time.sleep(0.0001)
        step_line.set_value(0)
        time.sleep(0.0001)


def start_conveyor():
    global motor_running, motor_thread

    if motor_running:
        return

    dir_line.set_value(0)
    enable_line.set_value(0)

    motor_running = True

    motor_thread = threading.Thread(
        target=step_motor
    )
    motor_thread.start()

    print("Conveyor started")


def stop_conveyor():
    global motor_running

    motor_running = False

    if motor_thread is not None:
        motor_thread.join()

    step_line.set_value(0)
    enable_line.set_value(1)

    print("Conveyor stopped")


def cleanup():
    stop_conveyor()

    dir_line.release()
    step_line.release()
    enable_line.release()
