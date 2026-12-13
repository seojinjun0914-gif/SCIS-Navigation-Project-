# SCIS Campus Navigator

## Open the map now

Extract the ZIP first. Double-click **SCIS_Navigator.html** in the extracted folder and open it in a modern browser. You can use this file on its own, even offline. The map, icons, fonts and route data are included. A ChatGPT account is unnecessary.

1. Leave **Main Gate** in the first box, type **C219** in the second and choose the room. Press **Find route**.
2. Follow the green arrows across the courtyard. Purple shows stairs or an elevator. Red marks the destination. The lower panel opens at the destination floor. The dots show room positions. Short lines connect dots to their labels.
3. Choose **C · 1F** or **C · 2F** to inspect a particular floor. On a phone, longer routes have a floor selector and arrows. Use the expand icon to enlarge the detailed plan. Select a room label to see its name, save it or start another trip.
4. Select **Start walkthrough** to follow the route in order. On a phone, first tap **Route steps**. Use the arrows to advance. A floor tab lets you inspect an intermediate landing and does not mean you should exit the stairway there.
5. For Korean, select **한국어** from the globe menu. You can search for **보건실**, **공연장**, **식당** or a room number. English, Chinese and French are available as well.

To explore independently, select a building on the map, then select a floor. Drag to rotate the 3D map, zoom in to pan or switch to 2D. The map supports the arrow keys, +, −, R and Home. The question mark opens the map guide and a link to the real courtyard panorama. Links to other websites need internet access.

## Run or edit in PyCharm

1. Open the entire extracted project folder in PyCharm and choose a Python 3.9 or newer interpreter.
2. Right-click **run.py** and select **Run**. It recalculates the routes in Python, refreshes **website/campus.js** and **SCIS_Navigator.html**, then opens the map in your browser. No installation is needed for this version.
3. Edit your source files, then run **run.py** again. The two generated files are replaced each time, so make lasting changes in the source files listed below.

| File | What to edit |
| --- | --- |
| campus.json | Room names, coordinates, walking connections and costs |
| routing.py | Python shortest paths and rules for elevators or walkway closures |
| website/words.js | Search terms, Korean and other translations |
| website/style.css | Fonts, colors and responsive layout |
| website/render.js | 3D buildings, field, trees and route lines |
| website/atlas.js | Detailed room map and floor controls |
| website/journey.js | Step instructions, route segments and orientation |
| website/app.js | Search, bookmarks and interaction |
| website/index.html | Page structure |
| run.py | Exports the single HTML file and route data |
| check.py | Verifies that every pair is connected and route restrictions work |

For example, to change a Korean name, find **placesKo** in **website/words.js**, edit the first Korean string for that place and run **run.py**. Keep the English identifier used as the lookup key. The original library identifier contains a spelling error, which is intentional for compatibility.

To move a room marker, find its record in **campus.json** and change the first two coordinates. These are the original map units. Moving a dot does not automatically reassign its corridor. To change a route, edit the room's **neighbors** and the corresponding corridor records. Each directed connection has a weight. A two-way path needs an entry in each direction. Keep location IDs stable so that bookmarks and links within the graph continue to work. The **floor** field controls the displayed level. The 3D renderer uses a fixed placement per building and level. Changes to a building footprint or adding a new level may require corresponding edits to the renderer and geometry.

For a local check in the PyCharm terminal, run these commands from the project directory.

```sh
python check.py
python run.py --build-only
```

After changing routes, inspect them in both directions. Check that all room numbers and entrances are current with SCIS before distributing a campus guide.

## Publish independently

**Simplest option** — Copy **SCIS_Navigator.html**, rename the copy **index.html** and upload it to the root folder of your own static website. Alternatively use the entire contents of **website/**, keeping the **assets/** directory beside **index.html**. You can also set **website/** as the publish directory on a static hosting service. A server running Python is unnecessary for either static option. Publish only the output you selected. When you update the map, run **run.py** and replace the online copy with the new export.

**Optional Streamlit app** — Use a Python 3.11 environment. Keep the project folder together and run the following in its terminal.

```sh
python -m pip install -r requirements.txt
python -m streamlit run streamlit_app.py
```

For Streamlit hosting, include **streamlit_app.py**, **requirements.txt**, **run.py**, **routing.py**, **campus.json** and the complete **website/** directory in your own repository. Set **streamlit_app.py** as the entry point. This app uses Python to build the offline route tables. It does not require access to school accounts. The included Streamlit wrapper is optional and has not been run on a live Streamlit server here.

**Existing SCIS backend** — The separate **original_backend/** folder is for someone who already maintains the original Streamlit project. Its README explains how to use the new interface with the original Python routing and crowd service. This is the only version that calls the original service. Keep any private keys or service credentials outside public files.

## Scope and sources

- The starting map, 111 selectable locations and graph weights come from the [original SCIS project](https://github.com/danielpikachu/SCIS-3D-Dynamic-Navigation). The floor data is a snapshot. The two canteens are distinct. C223 and C227 share a single destination. The original map has shared coordinates for some rooms and stairs.
- The campus illustration uses two supplied photographs and the [courtyard panorama](https://maps.app.goo.gl/2cq2XVDDU6D6Qiet8) as references. No photo or Street View imagery is embedded. The field is a landmark. It has no selectable destination in the source graph.
- Floor diagrams are schematic. The anchors come from the campus coordinates, and room labels are offset when necessary. White lines show mapped corridors. Green follows the connections in the campus graph. Route costs include floor changes and cannot be read as meters or minutes. The app has no GPS tracking, and the routes have not been walked or surveyed on campus.
- **LL** means the lower level. **B1** on a stair or lift icon is its identifier in Building B. The selected floor is shown separately. The Building B elevator option may leave stairs in A or C. The A–C Level 3 walkway can be excluded manually in Route options. Current crowd conditions, temporary closures and visit counts are unavailable in the independent versions.
- Language and saved places stay in the browser when local storage is available. Access to an offline map gives the viewer the room and route data. Choose the audience for your own deployment accordingly and confirm the school’s permission to distribute the map and use its name.
- DM Sans and Lucide license notices are in **website/assets/** and embedded in the standalone page.
