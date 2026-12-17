from setuptools import setup

setup(
    name='lamp_robot',
    version='0.1.0',
    packages=['lamp_robot'],
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/lamp_robot']),
        ('share/lamp_robot', ['package.xml']),
    ],
    entry_points={'console_scripts': ['lamp = lamp_robot.lamp:main']},
)
