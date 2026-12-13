# Tiong – Manual

Status: development version 0.4.0. What is still missing is listed at the end under “What this version cannot do yet”.

## What Tiong is for

In Pro Tools, Tiong replaces the voice in an original recording with a replacement voice, so that the person speaking cannot be recognized. Everything happens on this computer. Tiong does not open any connection to the network, and the operating system prevents any such connection.

Tiong never changes the original recording itself. The original stays in your session, and it does not leave the session folder.

## What you need

- Pro Tools 2026.4 or later, with a session open.
- The recording on a mono or stereo audio track.
- A selection of no more than 10 minutes.
- Pro Tools must be stopped when Tiong inserts the result. If playback is running, Tiong waits. Tiong never stops playback itself.

## Installing

There are two versions: `Tiong-…-intel.dmg` for Macs with an Intel processor and `Tiong-…-apple-silicon.dmg` for Macs with M1 and later. Which processor your Mac has is shown under Apple menu › “About This Mac”.

If your download consists of two files (`….dmg` and `….002.dmgpart`), put both in the same folder; macOS joins them by itself when you open the `.dmg` file.

1. Open the DMG and drag “Tiong” onto “Applications”.
2. The first time, open Tiong with the ctrl key held down: click on Tiong › “Open” › “Open”. Tiong is not yet notarized by Apple. If all you see is “Tiong can't be opened”, choose System Settings › Privacy & Security › “Open Anyway”.
3. Everything Tiong needs is contained in the app (about 3 GB). Installation works without internet, and Tiong never downloads anything later.

To remove Tiong, move it to the Trash. Settings and logs are stored in `~/Library/Application Support/Tiong`, `~/Library/Caches/Tiong` and `~/Library/Logs/Tiong`; you can delete these folders as well.

## In five steps

1. In Pro Tools, select the part with the recording, for example by clicking the clip. Which tracks are selected does not matter; only the selected region counts.
2. In Tiong, choose a replacement voice. With “Preview” you hear what it sounds like.
3. Choose the method: A converts the voice, B re-speaks the text.
4. Choose where the result goes: on a new track directly below the recording or on the recording's track.
5. Press “Disguise”. With Method B, you then check the text and approve it.

The top of the window always shows whether Pro Tools is connected and whether the network lock is active.

## The two methods

### Method A: Convert voice

The recording stays as it is; only the timbre of the voice is replaced. The result is exactly as long as the selection, down to the sample.

- **Protects:** the timbre of the voice.
- **Does not protect:** choice of words, dialect and accent, speech melody and tempo, pauses and breaths.

Anyone who knows the person well may still recognize them by their way of speaking. Use Method A when every syllable must stay in its place and this level of protection is enough.

### Method B: Re-speak transcript

Tiong transcribes what is said. You check and edit the text. Then the replacement voice speaks it anew.

- **Protects:** timbre, speech melody and tempo, pauses and breaths, dialect and accent in pronunciation.
- **Does not protect:** choice of words and content, unless you change them in the transcript.

Before approval, you choose the length of the new version. In both cases, Tiong re-speaks each segment of the transcript separately and keeps the pauses of the original.

- **Same length as selection** (default): The result is exactly as long as the original, down to the sample. The replacement voice speaks at the tempo of the person in the original, and each sentence starts where it starts in the original. From sentence to sentence, the tempo changes only slightly, so that it sounds natural. If a sentence is longer than in the original, the next one moves back a little; the pauses after it make up for this. If the tempo has to be changed significantly, or a sentence starts more than two seconds late, Tiong tells you. Then shorten the text or choose natural speaking length.
- **Natural speaking length:** Tiong does not change the tempo. The result may therefore be longer or shorter than the selection; Tiong tells you by how much.

If you delete the text of a segment, that part stays silent. Tiong remembers your choice.

## Isolating a voice (separate function)

“Isolate a voice” is a second, separate function of Tiong with its own tab at the top of the window. It has nothing to do with disguising: **it does not disguise, the voice stays recognizable.** To protect a source, use the “Disguise” tab.

What it is for: if several people speak in a recording, Tiong brings one of them to the foreground or isolates it completely. This works with mono and stereo recordings. Length and position stay sample-accurate, and the result goes to the same place.

### How to proceed

1. Switch to the “Isolate a voice” tab at the top.
2. In Pro Tools, select the section you want to process.
3. Choose how Tiong determines the voice (see below), what should come out, and where the result goes.
4. Press “Isolate voice”.

### Which voice?

- **Tiong detects the voices:** Tiong looks for the people in the selection and offers them as “Voice 1”, “Voice 2” and so on, each with a preview of a few seconds. You listen and choose with “Use this one”. As long as you do not choose, nothing happens in the session. After 30 minutes without a choice, Tiong discards the previews. Tiong offers at most six voices, and only people who speak alone for at least two seconds.
- **Reference voice:** In Pro Tools, select a section where only the wanted person speaks, at least 3 seconds, ideally from the same recording. Press “Remember selection as reference”. The session is not changed. Then select the section you want to process and start. Tiong remembers only a voice print (a series of numbers, no audio), in memory. It is valid for several jobs, is discarded after 30 minutes and deleted on quit. If two people speak in the reference, Tiong rejects it.
- **All voices:** Tiong creates a separate new track directly below the recording for each detected voice. The tracks are named like the source track with the suffix “.tiong Voice 1”, “.tiong Voice 2” and so on; the voice that speaks longest comes first. Each track sits at the same position and is exactly as long as the selection. What comes out on each track is set as for isolating a single voice: **Foreground** – the voice is in front, the others stay audible, lowered by the set distance; **Isolate** – only that voice, with silence in between. An isolated track heard on its own therefore sounds choppy, and pauses, room tone and noise are on none of the tracks. There is no choice to make here, the original stays untouched, and disguising is not possible. Where several people speak at once, remnants of the others stay on each track. Voices that only ever speak over others and never alone cannot always be assigned to a person reliably; they then get a short track of their own.

### What comes out

- **Foreground:** The chosen voice stays as it is; all others are lowered by the set distance (3 to 30 dB, default 12 dB). The quiet rest covers the places where the separation is not perfect. This is the better choice in most cases.
- **Isolate:** Only the chosen voice. Here you hear the limits of the separation most clearly.

The chosen voice and the rest together add up exactly to the original. With stereo, the position in the stereo image is preserved.

### Also disguise

With the checkbox “Disguise only the isolated person”, Tiong additionally converts the isolated voice with Method A (replacement voice from the “Disguise” tab) and mixes the rest back unchanged. With “Isolate”, the rest is dropped.

**Caution, source protection:** Separation is never complete. The original voice may still be faintly audible in the unchanged rest, especially where two people speak at once. Tiong points this out after the job. Listen to the section carefully. If in doubt, disguise the whole section in the “Disguise” tab or use “Isolate”. Isolating cannot be combined with Method B.

### How long it takes

On an Intel Mac, about twice the length of the section. It is faster on Apple Silicon. You can cancel at any time.

### Limits

Measured on real recordings (radio, dialect recordings, television debates):

- **Good:** conversations in which people take turns and briefly interrupt each other. This is the normal case in an interview.
- **Similar voices:** If two people sound alike (same gender, similar pitch, same dialect), Tiong confuses them in places. The other person is then lowered too little, or parts of the chosen person are missing. A reference from the same recording helps somewhat.
- **Reverb and room sound:** In reverberant rooms the separation works noticeably worse, and Tiong sometimes offers more voices than there are people.
- **Long simultaneous speech:** If someone speaks over another person continuously for many seconds (for example a reporter over a recording), Tiong separates this as long as the voices differ clearly and the room sounds dry. Audible remnants of the other voice remain, more than with short overlaps. With reverb or similar voices this case often fails: Tiong then assigns wrongly or does not find the voice. Tiong points out when the section contains overlaps.
- **Quiet voice under a loud one:** The separation also works when the wanted voice is clearly quieter than the other – usable up to about 15 dB difference, beyond that increasingly with remnants and gaps.
- **More than two at once:** Tiong separates simultaneous speech into two voices only. If three talk over each other, the result stays unclean.
- **Noise, ambience, music:** Tiong does not remove them. They stay with whoever is speaking. Tiong is not a denoiser.
- **High frequencies:** The models hear only up to 8 kHz. Above that, Tiong decides by the range below; sharp S sounds of the other person can therefore come through.
- **Very short interjections** (“mhm”, “yes”) under about one second are often assigned to the wrong person.
- Language and dialect do not matter; the separation works without speech recognition.

Always listen to the result. With “On a new track”, the original stays above it for comparison.

## Editor (expert mode)

The editor processes a section the way noise-reduction programs do: with a spectrogram and in layers. It does not disguise. You switch it on in the settings under “Expert mode”; then there is a third tab, “Editor”.

### How to proceed

1. Select the section in Pro Tools (at most 5 minutes) and choose **“Open selection in editor”** in the “Editor” tab (Command-Return).
2. Tiong fetches the section including handles and computes the layers. This takes about twice as long as the section.
3. The **editor window** opens. Edit, listen, compare.
4. **“Done: insert into Pro Tools”** (Command-Return) inserts the result – as with the other functions on a new track or on the recording's track, with handles. **“Discard”** (Command-Period) leaves the session unchanged after a question.

### The layers

- **Noise:** everything the noise reduction (DeepFilterNet3) does not consider speech – hiss, wind, traffic, rattling.
- **Voice 1, Voice 2 …:** each recognized person separately. If Tiong recognizes only one person, the layer is called “Speech”.
- **Rest:** speech that does not clearly belong to one person, for example where two speak at once, and room sound.

Together the layers make up exactly the original. **“Solo”** plays a layer's unedited content, **“Hear what was removed”** the difference between original and result.

### Editing

- **Selection:** In the spectrogram you select time and frequency by dragging, in the waveform only time. Without a mouse: fields “From”, “To”, “From (Hz)”, “To (Hz)”. “Marked section” selects exactly the section marked in Pro Tools; the handles before and after are darkened. Without a selection, the tools act on the whole section.
- **Level of a layer:** “Mute”, “−6 dB”, “+3 dB” on each layer, or choose layer and level and “Apply to selection” (Command-G). The edges are faded softly (adjustable).
- **Gain line:** a volume line over the waveform – for everything or for one layer (field “Layer”). Double-click adds a point, dragging moves it, double-clicking a point deletes it. With the keyboard: select the waveform, left and right arrow select a point, up and down change it by 0.5 dB, Delete removes it; time and level are also available as fields next to it. The very bottom means muted.
- **Level loudness** (Command-Shift-L): Tiong measures how loud the speech is (loudness per ITU-R BS.1770 in 400 ms windows, i.e. like the “momentary” value, over speech only) and suggests a gain line for “Everything”. **Target:** default −23 LUFS (EBU R128), adjustable from −40 to −10 LUFS; switched off, the section keeps its average loudness. **Natural sound:** the distance to the target is evened out as a fixed base level. Fluctuations up to 1.5 dB stay as they are, only larger ones are evened out, by at most the set value (1 to 12 dB). Within speech the level changes only slowly; changes happen in the pauses. Pauses are not raised, no peak goes above −1 dBFS. **Response** (slider, 0.2 to 5 s, default 0.7 s): fast evens out almost every word, slow only whole sentences and paragraphs; applies the next time you level. Afterwards the panel shows how loud the speech was before and after, plus the integrated loudness. With a selection everything applies only there. The suggestion replaces the existing line of “Everything” in that range; you can then move the points, Command-Z takes it all back.
- **Noise with a profile:** Select a section where only the noise can be heard, “Remember selection as noise profile”, then select the section to process and “Apply noise reduction”. Good for steady noise; for everything else the “Noise” layer is the better choice.
- **Mains hum:** 50 or 60 Hz with harmonics, in the selection or on the whole section.
- **Undo** (Command-Z) and **Redo** (Command-Shift-Z) go step by step.

### Listening and view

- **Space** plays or stops; with a selection only the selection plays, with **Loop** (L) over and over. A click into the picture sets the play position.
- **A/B** (key B) switches between original and result at the same position; the spectrogram then shows the other one too.
- **Zoom in** (=), **Zoom out** (-), **Zoom to selection** (Z) and the slider below determine the visible section.

### Good to know

- Where you change nothing, the original is kept sample by sample. Changes happen only in the edited areas, with a short crossfade at their edge.
- The editing exists only in memory and is not saved. After 60 minutes without a change and without listening it is discarded; the session then stays unchanged. Five minutes before, the window warns you; “Keep open” extends the time limit.
- While you type in a number field, the keys without Command (Space, B, L, =, -, Z, Esc) as well as Command-A and Command-Z rest; they then act in the field.
- The editor cannot be operated via the MCP server because it hands out audio.

## Replacement voices and preview

There are 24 voices: “Female 1” to “Female 12” and “Male 1” to “Male 12”. Within each group they are ordered from the highest to the lowest pitch, so neighboring numbers sound similar. All are dry, that is, without room or reverb. Every voice is artificial; a speech model generated it from a description. None of them is based on a recording of a specific person. There are no children's voices.

The voices are shown in a list. Click into the list and move through the voices with the up and down arrow keys. If “Preview when switching” is turned on (default), each voice starts playing as soon as you select it. If you scroll through quickly, you only hear the voice you stop at.

With the “Favorite” checkbox next to a voice, you mark voices you need often. Favorites appear at the top of the list under “Favorites”. The mark stays saved until you remove the checkmark again.

“Preview” (Command-P) plays the sample of the selected voice again through this computer's audio output. Pressing it a second time stops it. What you preview is the replacement voice, not the finished result.

Before every job, Tiong checks whether the replacement voice resembles the voice in the recording, and if so, cancels. For very short selections (under one second) Tiong cannot check this and tells you so.

## Sound of the replacement voice (Method B)

Under Settings › “Sound of the replacement voice (Method B)” you set two sliders. They apply to all new jobs with Method B; they have no effect on Method A.

- **Liveliness:** More liveliness brings more speech melody, but also more pitch outliers that sound artificial. Less sounds more even, but more mechanical.
- **Expression:** How strongly the voice emphasizes. A lot of expression can sound exaggerated.

The middle (50 percent) is the recommended setting. Change it in small steps and listen to the result. “Reset to middle” takes you back to the recommendation. The sliders can also be operated with the arrow keys.

## Languages: German and English

**Interface language:** In Settings › “Sprache der Oberfläche / Interface language” you choose Deutsch or English. Tiong then switches menus, messages, notes, the names of the replacement voices and this manual. On first launch, Tiong follows the language of macOS. Notes about a job that is already running when you switch stay in the previous language.

**Language of the recording:** Before you start, choose under “Language of the recording” whether the person speaks German or English. This applies to Method B: speech recognition transcribes in that language, the replacement voice speaks with the matching pronunciation, and numbers, years, dates, times and amounts are written out according to the rules of that language (in English, “2019” becomes “twenty nineteen”). Method A does not depend on the language. Choose the language of the recording, not of the interface: a wrong setting can make recognition worse or translate the text instead of transcribing it.

## Checking and approving the transcript (Method B)

After recognition, Tiong shows the text in segments. Before each segment, its position in the session is shown.

- Read every segment. Recognition makes mistakes, especially with dialect and names.
- Change wording that could identify the person: favorite words, places, names, job titles.
- Whatever is in the field will be spoken. An empty segment is skipped.
- “Approve and re-speak” (Command-Shift-Return) continues. Without your approval, Tiong speaks nothing.
- After approval, the text can no longer be changed.

A transcript that nobody works on for 30 minutes is discarded by Tiong to protect the source. The job then ends, and the session remains unchanged. Below the text you see how much time is left. As long as you are typing, the time limit keeps starting over. “Extend time limit” (Command-Shift-F) restarts it even without a change. Two minutes before it runs out, the notice also appears at the top of the window.

As long as the transcript is visible, Tiong asks the system to keep the window out of screenshots and screen sharing. Do not rely on this alone: do not share your screen while a transcript is open. Text you copy from the transcript stays on this computer and is cleared from the clipboard as soon as the transcript is closed.

Names and technical terms that are pronounced incorrectly can be entered in the pronunciation dictionary in Settings. Do not enter any names there that would reveal the source: the list stays saved on this computer.

## Where the result goes

- **On a new track:** Tiong creates a track directly below the recording, named like the source track with the suffix “.tiong”. The recording remains audible; mute or delete it before you broadcast. Afterwards, Tiong measures in Pro Tools whether the result sits sample-accurately.
- **On the recording's track:** The result covers the selection. If it is shorter, Tiong fills the rest with silence, so that nothing of the original remains. If it is longer, Tiong falls back to a new track, so that nothing is overwritten. Here Tiong cannot verify the position; listen to the passage to check.

In both cases, the original remains in the clip list and in the session's audio files. If the session leaves your organization, you must remove it there yourself.

The clip Tiong inserts says in its name what was done: for example “Tiong_Disguised-A_weiblich-05_3f2a” (Method A with this replacement voice), “Tiong_Disguised-B_…”, “Tiong_Foreground-12dB_…”, “Tiong_Isolated_…” or “Tiong_Voice-2_Isolated_…”. The four characters at the end keep several results apart. Track name, session name and content are never part of the clip name.

**Handles:** Tiong also processes a little before and after the selection, 1 second each by default (adjustable under Settings → “Handle length”, 0 to 5 seconds). Exactly the selection is inserted. The processed handles sit hidden in the clip; if you extend the clip edges in Pro Tools, they appear – disguised or processed like the rest, never the original. If the selection is closer to the start of the session than the handle length, correspondingly less is taken at the front. No handles apply when remembering a reference voice. If Pro Tools does not accept the clip with handles, Tiong inserts the result without handles and says so in a note.

You can take back the insertion in Pro Tools with “Undo”.

## Continuing to work while Tiong is processing

At the start, Tiong remembers the track and position of the selected region and fetches that range from Pro Tools. After that you can keep working in Pro Tools: select other clips, edit, play back. The result always goes to the place that was selected at the start. Tiong does not change your track selection or your selection.

If playback is running when the result is ready, Tiong waits and shows “Please stop playback in Pro Tools”. As soon as you stop, Tiong inserts the result. Until then you can cancel the job. After 30 minutes of playback, Tiong gives up and discards the result.

If the selected region spans several tracks, Tiong takes the one that has audio in the region. If several have audio, Tiong asks you to select the recording on its own track only.

## Notices after the job

- **Quieter than the original:** The original is often mixed hotter than the new voice. To prevent clipping, Tiong lowers the level and states the value. Match the level on the clip.
- **Tempo changed significantly:** only with Method B and “Same length as selection”. The replacement voice naturally speaks considerably faster or slower than the person in the original; Tiong has adjusted its tempo. This may be audible. Shorten the text or choose “Natural speaking length”.
- **Segment not spoken cleanly:** only with Method B. The replacement voice did not stop speaking in one segment. Tiong then automatically tries twice more. If that does not work, Tiong inserts nothing. Try again, choose a different voice, or split the segment differently in the transcript.
- **Sentence starts later than in the original:** only with Method B. The sentences before it are longer than in the original. Shorten the text there if it bothers you.
- **Debug log:** Under Help › “Show Debug Log in Finder” you will find a detailed log of the last hour (steps, times, lengths, tempo). It contains no wording, no track or session names and no audio. Tiong deletes older entries itself. If an error occurs, you can pass the file on.
- **Filled with silence** or **moved to a new track:** see above.
- **Position not verified:** Listen to the passage to check.

## When something does not work

Every message says what happened, whether the session was changed, and what you can do. The most common cases:

- **Pro Tools is not responding:** Usually a dialog is open in Pro Tools. Close it and try again.
- **No track or no range is selected, or several tracks:** Select exactly one audio track and one range.
- **Playback is running at the start:** Stop it and start the job again. If it only starts running once the result is ready, Tiong waits (see “Continuing to work while Tiong is processing”).
- **The replacement voice sounds like the voice in the recording:** Choose a different voice. This message also appears if the passage has already been disguised with this voice. In that case, first undo the insertion in Pro Tools.
- **Outcome unknown:** Pro Tools stopped responding during insertion. Tiong then does not know whether the result was inserted. The message names the track and the clip you should check.
- **Outbound connection attempts blocked:** Stop working and report this to your technical staff.
- **Network lock not active:** Tiong does not start at all in this case.

If macOS asks whether Tiong may control another application, answer “Don't Allow”. Tiong never needs this.

Details for technical staff are in the log in the folder “Library/Logs/Tiong” in your home folder. It contains no content from the recording.

## Keyboard

- Disguise: Command-Return
- Cancel: Command-Period
- Approve and re-speak: Command-Shift-Return
- Preview and stop: Command-P
- Method A and Method B: Command-1 and Command-2
- Tabs “Disguise” and “Isolate a voice”: Command-Shift-1 and Command-Shift-2
- Isolate voice (in the “Isolate a voice” tab): Command-Return
- Remember selection as reference: Command-R
- Text larger, smaller, normal: Command-Plus, Command-Minus, Command-0
- Extend time limit: Command-Shift-F
- “Editor” tab (expert mode): Command-Shift-3; in the editor window: Space, B, L, =, -, Z, Command-Z, Command-Shift-Z, Command-G, Command-Shift-L, Command-A, Esc, Command-Return, Command-Period (see “Editor”)
- Settings: Command-Comma

The commands for the job are in the menu bar under “Job”, the text size under “View”. This manual and the licenses can be found under “Help” and in the Settings window. Where the result goes and the color scheme are chosen in the window.

To reach all controls with the Tab key, turn on “Keyboard navigation” in System Settings under “Keyboard”. In the text fields of the transcript, the Tab key takes you to the next segment.

## Appearance and accessibility

In Settings you choose the appearance:

- **Match system:** follows the macOS settings.
- **Standard.**
- **For red-green color blindness:** states are distinguished by blue and orange, and always also by shape and text.
- **High contrast.**

No state can be recognized by color alone. You set the text size in Settings or with Command-Plus and Command-Minus. VoiceOver announces state changes, errors and warnings.

## Control by other applications (MCP server)

Through the MCP server, another application can operate Tiong, for example a voice assistant. It is off after installation.

When you turn it on, Tiong warns you: what Tiong tells the other application may leave the computer if that application does not work entirely locally. As long as the MCP server is on, this is shown at the top of the window.

There are two levels:

- **Control:** The application can start and cancel jobs and read the progress. It receives no wording and no names of sessions, tracks or clips. You approve the transcript in the Tiong window.
- **Content:** In addition, the application can read, edit and approve the transcript and sees the names. Turn this on only if the assistant demonstrably runs entirely on this computer. Every release of data is logged.

Only a human can flip the switch in Tiong, never the other application.

## Privacy in brief

- No connection to the outside, enforced by the operating system.
- During processing, the recording is held only in memory. The file that Pro Tools briefly writes to the session folder for this purpose is deleted by Tiong immediately after reading it.
- The transcript is held only in memory and is discarded after the job.
- When quitting, Tiong deletes its temporary folders and access keys.
- Isolating a voice: the previews of the detected voices and the voice print of the reference exist only in memory. The previews disappear with the choice, the voice print after 30 minutes and on quit. Tiong does not hand out previews via the MCP server.
- The logs contain no content and no names from the session. Exception: if Pro Tools rejects a command, the wording of that rejection appears in the log, and it may contain a track name.

## Technical description

### Architecture

Tiong consists of four parts, all of which run on this computer:

1. **The app** (this window, written in Swift). It contains no business logic. It starts the service and talks to it through a local interface.
2. **The service** (Python). It controls Pro Tools, runs the jobs and provides the interface (HTTP, only on 127.0.0.1).
3. **The compute process** (Python with ONNX Runtime). This is where voice conversion and speech synthesis run, using the Chatterbox Multilingual model. It is separate from the service, so that the service always responds and a cancellation takes effect immediately. After 10 minutes without a job, it exits and frees its memory (up to 2 GB).
4. **Speech recognition** (whisper.cpp with the Whisper large-v3-turbo model) as a separate process, only during Method B. The audio goes in through a pipe and the text comes out through a pipe; no file is created.

The app shuts down the service when it quits. The service also shuts itself down if the app disappears.

### Network lock

The app and the service restart themselves inside a macOS sandbox (`sandbox-exec`) that is enforced by the kernel. Only connections to the local computer are allowed. All child processes inherit the lock; it therefore also applies to every library, regardless of the language it is written in.

- All outbound network connections are blocked, including name resolution.
- Writing to folders synchronized by a cloud service (iCloud Drive, CloudStorage, Dropbox, OneDrive, Google Drive, Nextcloud, ownCloud, Box) is blocked, as is access to the system's transfer services.
- At startup, Tiong tests whether the lock is effective: a connection attempt to a reserved test address must fail. Otherwise Tiong does not start.
- In addition, a second layer in the Python code reports every outbound connection attempt in the log and in the window. Attempts from other code are also blocked by the kernel, but Tiong cannot count them.

What cannot be blocked this way is the remote control of other applications via Apple Events. There, macOS asks the human; see “When something does not work”.

For technical staff: the lock does not prevent a faulty component from additionally opening the port of the local interface on the local network. Therefore, turn on the macOS firewall on the computer.

### Interface

Everything the app can do goes through the local interface under `/v1`. It listens only on 127.0.0.1, on a port chosen anew at every start, and requires an access key that is generated anew at every start. The port and key are stored in files that only your user can read, and are deleted when quitting. The service rejects requests from web pages.

The app and the MCP server have different keys. The MCP server's key may only do what is described under “Control by other applications”.

Errors always have the same form: a code, a severity, a sentence in the interface language, and an indication of whether the session was changed.

### Course of a job

1. **Read:** session, format, selected track and range (PTSL: `GetSessionName`, `GetSessionPath`, `GetSessionSampleRate`, `GetSessionBitDepth`, `GetTrackList`, `GetEditSelection`).
2. **Export:** Pro Tools writes the selection as a file to the hidden folder `.tiong-temp` in the session folder (`BounceTrack`). The session itself does not change in the process. Tiong reads the file and deletes it immediately.
3. **Compute:** Method A converts in segments of at most 10 seconds, cut at pauses. Method B recognizes the text, waits for your approval and then speaks sentence by sentence. Before synthesis, Tiong spells out numbers, dates and abbreviations.
4. **Check result:** Empty, faulty or far too quiet results are never inserted. Short fades at the beginning and end, level protection at −1 dBFS.
5. **Insert:** Beforehand, Tiong checks whether the track and selection are still the same and the transport is stopped. Then import into the clip list (`ImportAudioToClipList`), a new track if needed (`CreateNewTracks`), placement at the first sample of the selection (`SpotClipsByID`). In Shuffle mode, Tiong switches to Slip for this step and back afterwards. This step cannot be cancelled.
6. **Verify:** With a new track, Tiong reads the passage back from Pro Tools and compares it with the result.
7. **Clean up:** Temporary folders and the transcript are deleted, even after an error or cancellation.

Only one job runs at a time. Every command to Pro Tools has a time limit, and so does every computation.

### Isolating a voice

In the compute process, with ONNX Runtime, without further programs:

1. **Who speaks when:** The model pyannote segmentation-3.0 (6 MB) reports, in windows of 10 seconds, which of up to three people is speaking and where they overlap.
2. **Who is who:** Pieces of 1 to 3 seconds in which someone speaks alone get a voice print from Chatterbox's speaker encoder (the same as for disguising). Similar prints are grouped into people; the reference or your choice determines the target person.
3. **Separating:** All places with speech go through the separation model TIGER-speech (16 kHz, 53 MB), in windows of 6 seconds. The result is used only where two people speak at once – including where step 1 did not notice it but the separation model finds two voices. Where someone speaks alone, the original stays untouched.
4. **Back to session quality:** The result becomes a mask over time and frequency, which Tiong applies to the original at full sample rate and to each channel. That is why length, position, stereo image and high frequencies are preserved, and target voice plus rest add up to the original.

Export from Pro Tools, checking, inserting and cleanup run as for every job. “Remember reference” only exports and inserts nothing.

### Formats

Sessions with 44.1 to 192 kHz and 16 bit, 24 bit or 32 bit float, mono and stereo. The models work internally at 24 kHz (recognition: 16 kHz); the result is converted to the session's sample rate and therefore contains nothing above 12 kHz.

### Files and folders

- `Library/Application Support/Tiong`: models, replacement voices, settings and, during operation, the access keys.
- `Library/Logs/Tiong`: the service's log (`backend.log`) and the log of MCP switching and data releases (`audit.log`).
- `Library/Caches/Tiong`: fallback temporary folder in case the session folder is not writable.
- In the session folder: `.tiong-temp`, only during a job.

All files that Tiong creates are readable only by your user. Crash dumps are turned off.

### Components

Which software is included in Tiong, and under which licenses, is listed in the “Licenses” section.

## What this version cannot do yet

- Tiong is not notarized by Apple; the first time you open it, ctrl-click › “Open” is required.
- On Apple Silicon, voice conversion and speech synthesis run on the processor, not on the graphics chip; only speech recognition uses it. A test with Pro Tools on Apple Silicon is still pending.
- The MCP server can be switched on and off, but the program for it is still missing.
- The finished result cannot be previewed before insertion.
- The replacement voices are usable, but not outstanding. With Method B, the speech rhythm sounds mechanical in places, and speech synthesis occasionally alters words. There are no children's voices.
- Isolating a voice has clear limits with similar voices, reverb and long simultaneous speech; see “Limits” there. The function has not yet been measured on Apple Silicon and not yet tried end to end with Pro Tools.
- In Method B, Tiong supports recordings in German and English only. Multilingual recordings are only recognized in the selected language.
- The check “Replacement voice resembles the recording” is unreliable with telephone sound, heavy noise and very short selections.
