RØDECaster Duo & Pro II — USB HID & SyncTree Protocol Specification


1. High-Level Overview

The RØDECaster Duo and RØDECaster Pro II run an embedded Linux ARM64 application (rc_audio_mixer) built on the JUCE C++ framework. Instead of exposing separate MIDI or vendor commands for every knob, fader, and pad, the console maintains its entire live state in an in-memory hierarchical tree called a juce::ValueTree (referred to internally as SyncTree).
Control software (such as RØDE Central or a Linux client) communicates with the console over a vendor-specific USB HID interface using two parallel channels:
1. System Command Channel (Report ID 0x01 / 0x02): Short 64-byte ASCII control commands for low-level device actions (ping, bootloader/mass-storage triggers, queries).
2. State Synchronization Channel (Report ID 0x03 / 0x04): A 256-byte chunked binary stream carrying a juce::ValueTreeSynchroniser protocol (SyncMultiServer). After an initial handshake, the console sends a complete snapshot of its ValueTree (~148 KB) and then streams real-time binary diffs whenever any control changes on either side.

2. USB Device & HID Endpoint Discovery

To connect to the console in normal operating mode, open the vendor-defined HID interface matching the parameters below:

Attribute	RØDECaster Duo	RØDECaster Pro II / Pro	Notes
USB Vendor ID (VID)
	0x19F7	0x19F7	RØDE Microphones
USB Product ID (PID)
	0x0079 / 0x0050 / 0x0093 / 0x0095	0x0030 / 0x005C / 0x005D	Normal composite USB Audio + HID modes (0x0030: Pro/Pro II)
HID Usage Page
	0xFF00	0xFF00	Vendor-defined usage page
USB Interface Number
	9	9	Fallback filter if usage_page is unavailable
Board Identifier
	boardType = 1	boardType = 0	Found in SyncTree under SYSTEM (path=[15])

Important HID Write Rule: Every packet written to hid.device.write() must be padded with 0x00 bytes to the exact fixed report size (64 bytes for Report ID 0x01, 256 bytes for Report ID 0x03), with byte 0 set to the Report ID.

3. Layer 1: USB HID Report Framing


A. Summary of HID Report IDs


Report ID	Direction	Packet Size	Usable Payload	Role
0x01
	Host → Device	64 bytes	63 bytes	Send single-byte ASCII system command
0x02
	Device → Host	64 bytes	63 bytes	Receive system command reply (ACK / NACK / status)
0x03
	Host → Device	256 bytes	255 bytes	Send chunked SyncMultiServer (ValueTree) message
0x04
	Device → Host	256 bytes	255 bytes	Receive chunked SyncMultiServer (ValueTree) message


B. System Command Channel (Report ID 0x01 & 0x02)


Host → Device (Report ID 0x01, 64 bytes)


Byte Offset	Size	Value / Type	Description
0
	1 byte	0x01	HID Report ID
1
	1 byte	uint8 (ASCII)	Command character (see table below)
2..63
	62 bytes	0x00	Zero padding


Known System Command Characters (Byte 1)


ASCII	Hex	Command Name	Device Behavior & Reply (Report ID 0x02)
'P'
	0x50	Ping / Alive Check	Replies 0x41 ('A') if mixer engine is active
'V'
	0x56	Version / Query	Queries system/firmware readiness
'S'
	0x53	Sync State Request	Queries synchronization readiness
'M'
	0x4D	Mass Storage Mode (SD)	Re-enumerates USB as 19f7:004F (SD card only; disconnects SyncTree HID—avoid for pad uploads)
'B'
	0x42	Bootloader / DFU	Reboots console into firmware update mode
'R'
	0x52	Reset / Restart	Triggers soft reset


Device → Host (Report ID 0x02, 64 bytes)


Byte Offset	Size	Value / Type	Description
0
	1 byte	0x02	HID Report ID
1
	1 byte	uint8	0x41 ('A') = ACK / Success, 0x4E ('N') = NACK / Busy
2..63
	62 bytes	uint8[]	Optional response data, zero-padded


C. Chunked Binary Stream (Report ID 0x03 & 0x04)

SyncMultiServer messages can range from a 12-byte property update to a ~148 KB full tree dump. Because each HID report carries at most 255 bytes after the Report ID, messages are framed into 256-byte packets:

First Packet (offset == 0, 256 bytes)


Byte Offset	Size	Type	Description
0
	1 byte	uint8	Report ID (0x03 Host→Device, 0x04 Device→Host)
1..4
	4 bytes	uint32_le	total_payload_len: total byte length of the reassembled message
5..255
	251 bytes	bytes	First min(251, total_payload_len) bytes of payload (zero-padded if shorter)


Continuation Packets (offset > 0, 256 bytes each)


Byte Offset	Size	Type	Description
0
	1 byte	uint8	Report ID (0x03 Host→Device, 0x04 Device→Host)
1..255
	255 bytes	bytes	Next min(255, remaining) bytes of payload (zero-padded to 256 bytes)


Mandatory Unlock Handshake

Upon opening the HID device, the console will not transmit any Report ID 0x04 packets until the host sends the 4-byte magic constant 0xB0A710AD (little-endian: ad 10 a7 b0) wrapped in a Report ID 0x03 frame:
Show Code
Download diagram SVG
Immediately after receiving this packet, the console streams back Opcode 0x02 (fullSync) containing the entire ValueTree.

4. Layer 2: JUCE Binary Data Types

Inside every reassembled SyncMultiServer message, fields are encoded using JUCE's binary stream primitives:

A. Unsigned compressedInt

Used for string lengths, child counts, path depths, and child indices.
• Byte 0 (num_bytes): Number of bytes that follow (0 to 4).
• Bytes 1..num_bytes: Unsigned little-endian integer value.
• Critical Note: Always decode compressedInt as unsigned (int.from_bytes(raw, "little", signed=False)). Child indices in SyncTree frequently exceed 127 (e.g., 0xA7 = 167, 0xDB = 219) and must not be sign-extended.

B. Node Path

Addresses any node in the ValueTree starting from the root (Rodecaster).
• depth: compressedInt (number of hops from root; 0 = root itself).
• indices[0..depth-1]: depth consecutive compressedInt values, each giving the 0-based index into current_node.children.

C. Null-Terminated UTF-8 String

• utf8_bytes followed by 0x00.

D. Typed juce::var Value

Used to encode property values in propertyChanged (0x01) and serialized ValueTree nodes:

Field	Size	Encoding	Description
total_size
	compressedInt	1 + len(data)	Byte count of type_tag + data
type_tag
	1 byte	uint8	Identifies the variant data type (table below)
data
	total_size - 1	Varies	Raw value payload


type_tag	JUCE Type	data Length	data Wire Format
0x00
	void / Undefined	0 bytes	Empty
0x01
	int32	4 bytes	Signed 32-bit little-endian integer (<i)
0x02
	bool (True)	0 bytes	Implicit True (no payload bytes)
0x03
	bool (False)	0 bytes	Implicit False (no payload bytes)
0x04
	double (float64)	8 bytes	IEEE-754 64-bit little-endian float (<d)
0x05
	String	N + 1 bytes	UTF-8 string bytes + 0x00 null terminator
0x06
	MemoryBlock	N bytes	Raw binary blob (total_size - 1 bytes)
0x07
	int64	8 bytes	Signed 64-bit little-endian integer (<q)


E. Serialized ValueTree Node (ValueTree::writeToStream)

Used recursively inside fullSync (0x02) and childAdded (0x03):
1. type_name: Null-terminated UTF-8 string (e.g., "PAD", "CHANNEL", "MIX").
2. num_props: compressedInt
3. Repeat num_props times:
	• prop_name: Null-terminated UTF-8 string
	• prop_value: Typed juce::var
4. num_children: compressedInt
5. Repeat num_children times:
	• Recursive ValueTree node

5. Layer 3: ValueTreeSynchroniser Opcodes

Byte 0 of every reassembled SyncMultiServer message is the synchronization opcode:

Opcode	Name	Direction	Wire Layout After Opcode Byte
0x01
	propertyChanged	Bidirectional	[Path] + [prop_name: str0] + [value: juce::var]
0x02
	fullSync	Device → Host	[root_node: Serialized ValueTree]
0x03
	childAdded	Bidirectional	[parent_path: Path] + [insert_index: compressedInt] + [new_node: Serialized ValueTree]
0x04
	childRemoved	Bidirectional	[parent_path: Path] + [child_index: compressedInt]
0x05
	childOrderChanged	Bidirectional	[parent_path: Path] + [old_index: compressedInt] + [new_index: compressedInt]
0x06
	propertyRemoved	Bidirectional	[Path] + [prop_name: str0]


6. SyncTree Schema & Control Map

The root node (path = [], type "Rodecaster") contains top-level subsystem children at fixed indices:

Path	Node Type	Description	Key Writable & Readable Properties
[0]
	PHYSICALINTERFACE	Physical controls & meters	Children: FADER (faderLevel 0..127), POT/YPOT (potLevel 0..127), METER (meterLevelL/meterLevelR 0.0..1.0), PADBUTTON (padButtonPressed bool)
[1]
	EMERGENCYMUTE	Master emergency mute	emergencyMuteActive (bool)
[7]
	GUI	Touchscreen & UI state	selectedBank (int, 0-based active pad bank), screenBrightness (float), metering (int)
[10]
	OUTPUT	Master & monitor outputs	outputMonLevel (float), outputMonMute (bool), outputBTLevel (float), outputBTMute (bool)
[14]
	MASTERCHANNEL	Master bus processing	masterCompellorOn (bool), masterCompellorThreshold (float), masterDelayOn (bool)
[15]
	SYSTEM	Device info & USB modes	boardType (1=Duo, 0=Pro II), systemName (str), systemFirmwareVersion (str), transferModeType (0=Normal, 1=SD, 2=eMMC)
[47]..[56]
	CHANNEL (10 nodes)	Audio channels in fader order	channelInputSource (int), channelOutputMute (bool Mute), channelCueEnable (bool Solo), plus EQ/Compressor/Gate/De-esser/HPF/Aphex
[276]..[665]
	MIX (390 nodes)	Per-source submix matrix	Indexed by src_id * 13 + mix_col (mix_col=1 is Main Stereo Mix). mixLevelWithAnchor (`"<0.0..1.0>
[666]
	SOUNDPADS	SMART Pad definitions	Children are PAD nodes indexed by padIdx
[669]
	PADEFFECTS	Voice Effect DSP presets	Children are EFFECTS_PARAMETERS nodes matched by padIdx / effectsIdx


A. Channel Input Source IDs (channelInputSource)


ID	Source	ID	Source	ID	Source
0
	MIC 1	8	CHAT	11	PADS
2
	MIC 2	9	USB 2	-1	NONE (Unassigned fader)
7
	USB 1	10	BT (Bluetooth)		


B. SMART Pad Properties (SOUNDPADS [666] → PAD)


Property	Type Tag	Values / Meaning
padIdx
	0x01 (int)	Global 0-based slot index (bank * pads_per_bank + slot). Duo: 0..41 (7 banks × 6 pads; 42..47 reserved for video switcher). Pro II: 0..63 (8 banks × 8 pads).
padName
	0x05 (str)	Display label shown on the RØDECaster screen
padType
	0x01 (int)	1 = Sound Pad, 2 = Voice Effect, 3 = Mixer / Censor / Ducking, 6 = MIDI / Control
padColourIndex
	0x01 (int)	0 Red, 1 Orange, 2 Amber, 3 Yellow, 4 Chartreuse, 5 Green, 6 Cyan, 7 Blue, 8 Indigo, 9 Purple, 10 Lilac, 11 Magenta
padFilePath
	0x05 (str)	Internal path on eMMC: "/Application/emmc-data/pads/{padIdx + 1}/{filename}.wav"
padPlayMode
	0x01 (int)	0 = One-Shot, 1 = Momentary (Hold), 2 = Toggle / Loop
padLoop / padReplay
	0x02/0x03 (bool)	Loop playback / allow retrigger while playing
padGain
	0x04 (float)	Playback gain offset in dB (-30.0 to +12.0)
padEnvFadeIn / Out
	0x04 (float)	Normalized envelope fade duration (0.0 to 1.0)
padActive / padProgress
	Read-only	Live playback status (bool) and normalized playhead (0.0..1.0)

Triggering a Pad from Software: Do not write directly to padActive. Instead, send propertyChanged (0x01) setting padButtonPressed = True (0x02) and then False (0x03) ~60 ms later on the PADBUTTON child at [0, slot_index] (where slot_index is 0..5 on Duo or 0..7 on Pro II for the currently active bank).

C. Voice Effect DSP Properties (PADEFFECTS [669] → EFFECTS_PARAMETERS)

When padType == 2, the audio engine looks up the EFFECTS_PARAMETERS child under [669] whose padIdx (or effectsIdx) matches the pad's padIdx:

Effect Group	Properties
Pitch Shift
	pitchShiftOn (bool), pitchShiftSemitones (float, -12.0 to +12.0)
Robot
	robotOn (bool), robotMix (float, 0.0..1.0), robotLevel (float, 0.0..1.0)
Megaphone / Distortion
	distortionOn (bool), distortionIntensity (float, 0.0..1.0)
Reverb
	reverbOn (bool), reverbMix (float, 0.0..1.0), reverbModel (int), reverbLowCut (float), reverbHighCut (float)
Echo / Delay
	echoOn (bool), echoMix (float, 0.0..1.0), echoDelay (float), echoDecay (float), echoLowCut (float), echoHighCut (float)
Voice Disguise
	voiceDisguiseOn (bool)


7. Internal eMMC Storage & Audio Upload Lifecycle

SMART pad .wav files are stored on the console's internal eMMC partition (/dev/mmcblk1p4, mounted internally at /Application/emmc-data), not on the microSD card.

Safe Upload Sequence (transferModeType: 0 → 2 → 0)

1. Enter eMMC Transfer Mode: Send propertyChanged (0x01) on path=[15] (SYSTEM) setting "transferModeType" = 2 (int32).
	• The console unmounts /Application/emmc-data locally and binds /dev/mmcblk1p4 to its USB Mass Storage gadget LUN (ro=0) without disconnecting USB Audio or SyncTree HID.
2. Mount on Host: Wait for the new USB block device (/dev/sdX) to enumerate, run udevadm settle, and mount the FAT32 volume (e.g., via udisksctl mount -b /dev/sdX --no-user-interaction).
3. Write Audio File:
	• Format audio as 48 kHz, 16-bit or 24-bit uncompressed PCM WAV.
	• Place a single .wav file inside /pads/{padIdx + 1}/{filename}.wav on the mounted volume (removing any previous file in that numbered folder).
	• Flush filesystem buffers (sync).
4. Unmount & Exit Transfer Mode:
	• Unmount the volume cleanly (udisksctl unmount / umount).
	• Send propertyChanged (0x01) on path=[15] setting "transferModeType" = 0 (int32).
	• The console detaches the USB storage LUN, remounts /dev/mmcblk1p4 internally, and reloads all SMART pad audio buffers.
5. Update SyncTree:
	• If the pad slot was empty, insert a new PAD node under [666] via childAdded (0x03) with padFilePath = "/Application/emmc-data/pads/{padIdx + 1}/{filename}.wav".
	• If the pad slot already existed, update padType = 1, padName, and padFilePath via propertyChanged (0x01).

