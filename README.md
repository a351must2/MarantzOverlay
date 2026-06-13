# MarantzOverlay
Python script to display an overlay in windows with the Marantz processor volume and surround mode.

I created this to solve the issue of the Marantz AV 30 being unable to display the OSD information when Variable Refresh Rate (VRR) is enabled.

The Python script monitors the Marantz PreProcessor using Telnet and will display an overlay in the upper left of Windows showing the current
volume level and the current surround mode.  It also adds a tray icon that shows the current volume. 

Adding a shortcut to the application in the "sheel:startup" folder on Windows will start the application with Windows.

As with my other Python script, this was vibe coded using Gemini since I don't know Python well enough to do these myself.
