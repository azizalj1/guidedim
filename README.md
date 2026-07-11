# GuideDim

Turn off or dim the Xbox guide-button LED on your controller — on Windows, where there's no built-in way to do it.

Works with controllers that speak GIP over USB: Xbox Series X|S / Xbox One pads, GameSir G7 / G7 Pro, and other licensed controllers. Tested on a GameSir G7 Pro.

![Python 3.8+](https://img.shields.io/badge/python-3.8%2B-blue) ![Windows](https://img.shields.io/badge/platform-Windows-lightgrey) ![License: MIT](https://img.shields.io/badge/license-MIT-green)

## Why

On Xbox you can dim the guide LED with Night Mode. On PC there is no such setting — the LED stays at full brightness. GuideDim sends the same standard LED command the Xbox uses (GIP command `0x0A`, documented in Microsoft's [MS-GIPUSB](https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-gipusb/e7c90904-5e21-426e-b9ad-d82adeee0dbc) spec) through Windows' own Xbox driver. No driver swaps, no admin rights, no dependencies.

## Use

Requires Python 3 on Windows, controller connected via USB.

**App:**

```
pythonw guidedim.py
```

Off / soft glow slider (0–47) / on.

**Command line:**

```
python xbled.py off          # LED fully off
python xbled.py dim 6        # dim (0-47)
python xbled.py on           # back to normal
python xbled.py list         # show detected controllers
```

## Good to know

- The setting is **not persistent** — the LED returns to full brightness when the controller power-cycles. Just run it again.
- Completely reversible and safe: it uses the same command the Xbox console sends, via Microsoft's `xboxgip.sys` driver.
- **USB cable only.** The GameSir 2.4GHz dongle accepts the LED command but doesn't forward it to the controller over the radio (verified on a G7 Pro), so wireless doesn't work. GuideDim detects the dongle and tells you.

## Credits

- LED command: Linux [xpad](https://github.com/torvalds/linux/blob/master/drivers/input/joystick/xpad.c) / [xone](https://github.com/medusalix/xone) drivers and the [MS-GIPUSB](https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-gipusb/e7c90904-5e21-426e-b9ad-d82adeee0dbc) spec
- Windows `\\.\XboxGIP` transport: reverse-engineered by [xbledctl](https://github.com/Leclowndu93150/xbledctl)

Made by [azizalj1](https://github.com/azizalj1) · MIT license
