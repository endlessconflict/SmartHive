# Live demo script: final presentation, 16 December 2026

About 7 minutes, after the slides. It follows slide 7: five parts of 1, 2, 1.5, 1.5 and 1 minutes. Two roles:

- **Speaker** talks to the audience and never touches the laptop.
- **Driver** clicks and switches windows, and says nothing unless the speaker asks.

Times are minutes from the start of the demo. The driver starts some scenarios early because the alerts they raise take time to open.

## Before the session (09:00, 33 minutes before the slot)

1. Docker Desktop running. In `demo/`, run `docker compose down -v`, then `docker compose up -d`. With the images already built, the app and all five nodes are up in about 25 seconds. Build the images the evening before (`docker compose up -d --build`) so that nothing downloads in the room.
2. Wait one minute for the first readings, then run `docker compose run --rm verify --quick` once, as a smoke test. Then `docker compose down -v` and `docker compose up -d` again, so the audience sees a clean apiary.
3. Windows, left to right:
   - the dashboard <http://localhost:8080>, signed in as `demo@smarthive.dev` / `SmartHive-Demo-2026`
   - the control panel <http://localhost:8090>
   - a second dashboard window in Chrome's device mode (F12, then Ctrl+Shift+M, iPhone 12 Pro, 390 x 844), signed in. This is the beekeeper's phone
   - the mailbox <http://localhost:8025>
   - a terminal in `demo/` with `docker compose stop mosquitto` typed and not yet sent.
4. Fallback: if the stack does not come up, play the recorded run of this script (5:23, kept with the final deliverables) and talk over it.

## 0:00 to 1:00. A working apiary

**Driver, at 0:00, without comment:** in the control panel press **Varroa outbreak** on `sim-0001` and **Overheating** on `sim-0005`. Both take about two minutes to open their warnings.

**Driver:** show the dashboard, then open **Hive 3 - Orchard**.

**Speaker:** "This is one apiary with five hives. Each hive has a node that sends temperature, humidity and weight every ten seconds. Hive 3 has a shaded band on its humidity chart. The system compared it with its own previous days. That is something to look at when convenient, so nobody gets an alarm for it."

## 1:00 to 3:00. Hornet attack

**Driver, at 1:00:** press **Low battery** on `sim-0003` (it pays off at 4:30), then **Hornet attack** on `sim-0002`. Go back to the dashboard.

**Speaker:** "A hornet has reached the entrance of hive 2. The node's camera sees it, and the detector runs on every frame on the node itself."

**Driver:** after about 6 seconds Hive 2 turns red. Open it. The picture shows the detector's box and confidence.

**Speaker:** "One frame is not enough. The node needs three positive frames out of ten. Then the alert is critical and goes everywhere the beekeeper is."

**Driver:** switch to the phone window: Hive 2 is red there too, and the bell shows the unread alert. Then open the mailbox. The email arrived about 10 seconds after the hornet, with the picture inline.

**Driver:** in the dashboard, open **Alerts**, then the hornet alert. Press **In progress**, type the note "entrance reduced", then press **Resolve with this note**.

**Speaker:** "The log shows who saw it, who acted, and when."

## 3:00 to 4:30. Varroa, overheating, power cut

**Driver:** back to the dashboard. The Varroa warning on Hive 1 and the heat warning on Hive 5 are open by now. Open Hive 1 and show a frame with the mites boxed.

**Speaker:** "Varroa is a slow problem, so it opens a warning, not an alarm. The node counts mites per bee seen and only reports the index."

**Driver:** in the control panel press **Cut all power** on `sim-0004`. Within a few seconds Hive 4 shows **Offline**. Press **Restore power**. The node is back and the offline alert closes by itself.

**Speaker:** "Before it went down, the node said goodbye. The server never has to guess."

## 4:30 to 6:00. The node under pressure

**Driver:** in the control panel point at the lines under `sim-0002`.

**Speaker:** "Every node here is held to the real Raspberry Pi 4. It gets 1.8 GB of memory, and the detector takes the Pi's measured 841 milliseconds a frame. The model really runs here, and this line shows its time on this laptop next to the Pi 4's time. During the hornet burst the camera gave more frames than the Pi can analyse, so the node dropped frames instead of queueing them without end."

**Driver:** point at `sim-0003`. Its pack has been running down since 1:00. The power warning is open, and the node shut itself down at 3 %. Press **Restore PoE**.

**Speaker:** "On a low pack the node shuts down cleanly before the SD card is at risk, and it comes back as soon as power returns."

**Driver, at 5:50:** in the terminal, press Enter on `docker compose stop mosquitto`.

## 6:00 to 7:00. Network down, nothing lost

**Speaker:** "The broker is down, so the whole field network is gone. The dashboard stops updating. The nodes keep measuring and keep every message in an outbox on the card."

**Driver, at 6:35:** run `docker compose start mosquitto`. Open Hive 1's temperature chart.

**Speaker, while the gap fills in (about 30 seconds):** "The nodes send what they kept, oldest first. The hole in the chart closes, and no reading is stored twice."

**Speaker, to close:** "What to remember: the node sees a lot, keeps little and loses nothing, on the resources of a Raspberry Pi 4."

## If something goes wrong

| Problem | What to do |
|---|---|
| Hive 2 is not red 20 seconds after the hornet | Keep talking about the 3-of-10 rule; it opens within a minute. If not, switch to the recording at the same point. |
| The email is late | Show the in-app inbox instead. The email path is in the recording. |
| The Varroa or heat warning is not open at 3:00 | Show the hive's rising chart and say the rule waits for a sustained value. |
| The gap has not filled at 7:00 | Close anyway. The verifier report shows the same test passed: 163 checks on a fresh stack. |
