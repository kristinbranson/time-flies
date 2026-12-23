// Hides the controls in the Android application until the screen is touched. build_android.py adds this to the website's page.

const SHOWN_MS = 8000;                       // how long the controls stay after a touch

const controls = document.getElementById('controls'), zoneSelect = document.getElementById('zone');
let hiding = null;                           // timer that hides the controls

/** showControls(): shows the controls, and hides them later unless there is another touch. */
function showControls() {
  controls.classList.remove('away');
  clearTimeout(hiding);
  hiding = setTimeout(hideControls, SHOWN_MS);
}

/** hideControls(): hides the controls, but not while the list of time zones is open, which takes the focus from the page. */
function hideControls() {
  if (document.hasFocus()) controls.classList.add('away'); else showControls();
}

document.addEventListener('pointerdown', showControls);
zoneSelect.addEventListener('change', showControls);
const nameDevice = () => { if (zoneSelect.options.length) zoneSelect.options[0].text = 'This device'; };
new MutationObserver(nameDevice).observe(zoneSelect, { childList: true });       // main.js fills the list once it has read the settings
nameDevice();
showControls();
