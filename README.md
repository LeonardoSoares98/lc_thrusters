# LC_Thrusters - FiveM

## About
A cold-gas thruster package for vehicles. Equipped cars get boost nozzles, lift thrusters for short hops and hovers, a flight computer that keeps them stable and lands them softly, stunt control in the air and an underbody fan that holds them on loops and walls.

## Installation
Install steps available on our docs: [Installation - LC Thrusters](https://docs.lixeirocharmoso.com/lc_thrusters/installation)

## The Ramp
The script comes with "The Ramp": a 21 m ramp that curls up a wall and upside down, a course for the underbody fan and the thrusters. It stands on an LSIA runway by default and is set in `Config.Ramp`.

- **Move it:** stand where the curve should start, face where the wall should rise and use `/thrusters_ramp_here`. It's for admins (ACE permission `command.thrusters_ramp_here`), moves the ramp for them only and prints the lines to paste in `Config.Ramp`. Turn the command off in `Config.Ramp.placementCommand` once the ramp is placed.
- **Speed limit:** `/ramp_speed [km/h]` caps the vehicle you drive while its wheels touch a surface, to hit the ramp at the same speed every run. `/ramp_speed` alone turns it off.
- **Disable it:** set `Config.Ramp.enabled = false`. The models are still streamed until you remove them.
- **Remove it:** disable it, then delete the `stream` folder and the `this_is_a_map` and `data_file 'DLC_ITYP_REQUEST'` lines in `fxmanifest.lua`.
- **Coming from the standalone `lc_thrusters_ramp`:** delete that resource and its `ensure` line, or the ramp spawns twice.
- **Rebuild the models:** `source/ramp/build_ramp.py` generates them with Blender 4.5 and the Sollumz add-on (`blender.exe -b --python source/ramp/build_ramp.py`). Import the files in `source/ramp/xml` with CodeWalker's RPF Explorer (Edit mode, right click > Import XML, keeping the texture folders next to them) and replace the files in `stream`.

## Exports
Exports available in our docs: [Exports - LC Thrusters](https://docs.lixeirocharmoso.com/lc_thrusters/exports)

## Our links
- Discord: [https://discord.gg/U5YDgbh](https://discord.gg/U5YDgbh)
- Tebex: [https://lixeirocharmoso.tebex.io](https://lixeirocharmoso.tebex.io)
- Docs: [https://docs.lixeirocharmoso.com](https://docs.lixeirocharmoso.com/lc_thrusters)
- Showcase: [https://youtu.be/26n22itGrPY](https://youtu.be/26n22itGrPY)
