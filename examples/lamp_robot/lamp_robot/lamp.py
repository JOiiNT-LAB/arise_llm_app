# Copyright (c) 2026 Intellimech. All rights reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0

"""A simulated lamp: the two services declared as skills in package.xml."""

import rclpy
from std_srvs.srv import SetBool, Trigger


def main():
    rclpy.init()
    node = rclpy.create_node('lamp')

    def reply(response, text):
        node.get_logger().info(text)
        response.success, response.message = True, text
        return response

    node.create_service(SetBool, '/lamp/set', lambda request, response: reply(
        response, f"Lamp {'on' if request.data else 'off'}"))
    node.create_service(Trigger, '/lamp/stop', lambda _, response: reply(
        response, 'Lamp stopped (off)'))
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
