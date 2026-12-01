# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The one cap on the length of the MCP server's instructions, which every test that adds a sentence is held to."""

#: characters: the instructions are read once per session; GH-4319 cut them from 7,767 to 5,605 and left this much room
MAX_INSTRUCTIONS_CHARACTERS = 5800
