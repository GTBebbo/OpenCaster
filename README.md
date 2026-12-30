# Rodecaster Linux

Hello niche problem friends with a Rodecaster and a desire not to use Windows (or Mac).

This is a simple set of tooling to be able to configure and manage your Rodecaster from Linux.
You can use this as a replacement for the RodeCaster Companion app which is only available on
Windows and Mac.

## Files

- `PROTOCOL.md` - What I got the Google Search AI Mode to produce when I was finished reverse
  engineering. Feel free to use this to create your own companion app!
- `rodecaster_sync.py` - Library for interacting with the Rodecaster.
- `rodecaster_tui.py` - A terminal interface for viewing the Rodecaster's state. This was the first
  PoC that we could talk to the Rodecaster.
- `rodecaster_configure_pads.py` - A terminal interface for configuring the smart pads on the
  rodecaster. Another PoC to show we can upload sounds and configure pads.
- `rodecaster_mass_storage.py` - I figured it would be useful to be able to make the rodecaster
  change modes at will. This is just a simple switcher. The AI somehow generated a lot of lines for
  such a simple task...

## Installation

We need to give ourselves permission to talk to the Rodecaster device as our user. To do this, copy
the 70-rodecaster.rules file to `/etc/udev/rules.d/70-rodecaster.rules`.

```bash
sudo cp 70-rodecaster.rules /etc/udev/rules.d/70-rodecaster.rules
# Reload the rules
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=hidraw --subsystem-match=usb
```

Next we need to make sure the one Python dependency, hidapi, is installed. you can use a virtualenv
or just install it globally:

```bash
pacman -Ys hidapi
```

[HID PyPi Project](https://pypi.org/project/hid/)

## Usage

### Editing PADs

To edit the pads, start the `rodecaster_configure_pads.py` python program:

```bash
python rodecaster_configure_pads.py
```

This should load the editor, which you can navigate with the arrow keys, number keys for quick
selecting a page / bank, and Enter / Space for selecting an option. You can use ESC to go back, and
`q` to quit.

Before doing changes that involve uploading files to the rodecaster, you need to be in "Transfer
Mode". You can switch modes by pressing `t`, this will mount / unmount the filesystem.

Selecting an empty PAD allows you to upload `u` a new audio file for a new sound pad.

> Under the hood, to upload an audio file to the Rodecaster, it sends a command to get it to switch
  to "Transfer Mode". This exposes a 5GB eMMC filesystem that can be mounted. So expect to see a
  "Mount drive" popup, although the scripts should automatically mount it. We can then copy files
  across to the filesystem. My understanding is that it requires 48 kHz 16-bit or 24-bit PCM WAV
  files.

```
=======================================================================================================================================
  RØDECaster SMART Pad Configurator | NORMAL MODE 
=======================================================================================================================================

   [1] PAD GRID                                           [2] PAD 1 SETTINGS (Slot #1) 

  ▶1: Music_Bed              2: Trombone                   Pad Name                  : Music_Bed
    [Sound Pad]               [Sound Pad]           
                                                           Pad Type                  : Sound Pad

   3: Applause               4: Airhorn                    LED Colour                : 0: Red
    [Sound Pad]               [Sound Pad]           
                                                           Audio File                : /Application/emmc-data/pads/1/Music_Bed.wav

   5: Crickets               6: Record_Scratch             Play Mode                 : One-Shot
    [Sound Pad]               [Sound Pad]           
                                                           Loop Playback             : False

        < Prev Bank               Next Bank >              Retrigger / Replay        : True

  Bank:  [1]   [2]   [3]   [4]   [5]                       Pad Gain (dB)             : -12.0 dB

                                                           Fade In (0.0-1.0)         : 0.00

                                                           Fade Out (0.0-1.0)        : 1.00


---------------------------------------------------------------------------------------------------------------------------------------
 Arrows + Enter/Space to select pad or bank | Keys 1-8 jump to bank | [D] Delete pad.
 [Arrows] Move  [Enter/Space] Settings / Bank  [1-5] Bank  [T] Transfer  [U] Upload  [D] Delete  [P] Play  [Q] Quit

```

### Viewing the live state

This was the first PoC script. It is purely visual and displays the Rodecaster
and updates live with use.

```bash
python rodecaster_tui.py
```

```
==================================================================================
  RØDECaster Duo (FW 1.7.3 | SN IR0012345) | Pkts: 1 | [S] Save JSON  [Q] Quit 
==================================================================================

  MIXER CHANNELS (MAIN MIX)
   MIC 1     USB 1      CHAT      PADS         BT      USB 2     MIC 2  
    ││        ││        ││        ││          ││        ││        ││  
    ││        ││        ││        ││          ││        ││        ││  
    ││        ││        ││        ││          ││        ││        ││  
    ██        ██        ██        ││          ██        ██        ││  
    ██        ██        ██        ││          ██        ██        ││  
    ██        ██        ██        ││          ██        ██        ││  
    ██        ██        ██        ││          ██        ██        ││  
    ██        ██        ██        ██          ██        ██        ││  
    ██        ██        ██        ██          ██        ██        ││  
    ██        ██        ██        ██          ██        ██        ││  
     70%       70%       70%       31%         69%       70%        0%
   [S] [M]   [S] [M]   [S] [M]   [S] [M]     [S] [M]   [S] [M]   [S] [M]

  HEADPHONE / MONITOR POTS
  HP0 [████░░░░░░]     HP1 [████░░░░░░]     HP2 [███░░░░░░░]     HP3 [███░░░░░░░]

  SMART PADS — BANK 1/5
   1: Music_Bed                2: Trombone
  [························]  [························]

   3: Applause                 4: Airhorn
  [························]  [························]

   5: Crickets                 6: Record_Scratch        
  [························]  [························]


```

## Context

I've been wanting to get this working in Linux for some time, and there's a few places where
others have also done some initial digging (eg. https://github.com/Jordan-Milner/rodecaster-control
which helped me get started).

Unlike previous efforts, I went from the other direction, looking at the firmware itself
rather than the companion app.

I had managed to get a copy of the Firmware on my rodecaster. Just by looking at the URL
it fetched an update from, which ironically is a zip of a linux Yocoto/Poky file system.
All the binaries are compiled so Ghidra was my friend although I've not used it before.

AI was my friend, but believe it or not, I used Google Search's AI Mode for all
the reverse engineering and PoCs. In fact I'm keeping the first commit as just what
Google Search AI Mode + Ghidra managed to produce. I didn't write any of the code...

Later commits I plan on cleaning this up (or maybe I have by now) into a simpler single binary,
de-AI-ify it, and maybe even make a proper GUI.

Feel free to contribute!
