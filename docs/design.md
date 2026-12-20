# Project Structure

## Modules

### main.py

`main.py` verifies or creates the configured output directory and starts the application interface.

### config.py

Contains default configuration values.  
Dimensions are in metres.  

```python
RACK_WIDTH = 0.8
RACK_DEPTH = 1.0
RACK_UNIT_HEIGHT = 0.04445
RACK_UNIT_COUNT = 42
RACK_HEIGHT = RACK_UNIT_COUNT * RACK_UNIT_HEIGHT
RACK_GAP = 0.003
AISLE_WIDTH = 1.0
DEVICE_WIDTH_RATIO = 0.9
DEVICE_DEPTH_RATIO = 0.9
```

Pyvista and colour default settings

```python
BACKGROUND_COLOR = "#17202a"
ROOM_COLOR = "#475569"
ROOM_OPACITY = 0.25
RACK_COLOR = "#8fa3b8"
RACK_LINE_WIDTH = 2
DEVICE_COLOR = "#3b38f8"
FUNCTION_COLORS = {
    "Compute": "#3a7fc9",
    "Storage": "#9b6e32",
    "Network": "#389a7e",
    "Other": "#865cb0",
}
FUNCTION_COLOR_HUE_STEP = 0.4
FUNCTION_COLOR_SATURATION = 0.72
FUNCTION_COLOR_BRIGHTNESS = 0.95
DEVICE_EDGE_COLOR = "#d8f3ff"
SHOW_DEVICE_EDGES = True
TEXT_COLOR = "#f8fafc"
HOVER_FONT_SIZE = 8
ROOM_RENDER_STYLE = "wireframe"
RACK_RENDER_STYLE = "wireframe"
GRID_SHOW_AXIS_LABELS = False
GRID_AXIS_TITLE = ""
ENABLE_TERRAIN_STYLE = True
CAMERA_UP = (0, 0, 1)
```

### interface.py

Builds the interface, loads room and asset inputs, creates the 3D scene, and starts or serves the application layout.


### filemanager.py

File loading and schema validation functions.


#### loadroom

Takes a YAML file as an input and expects the following blocks, keys and values:

```yaml
room:
  width: width in metres
  length: length in metres
  height: height in metres

power:
  feed_a1_capacity: 20000
  feed_a2_capacity: 20000
  feed_b1_capacity: 20000
  feed_b2_capacity: 20000
  feed_c1_capacity: 20000
  feed_c2_capacity: 20000
  feed_d1_capacity: 20000
  feed_d2_capacity: 20000
  rpdu_capacity: 14000
```

#### loadassets

Takes a CSV file as an input with the asset database, one device per row, with the following headers:  
```INDEX  NAME  ROW  RACK  RACK_UNIT  MODELNO  SNMP```

`SNMP` contains the device hostname used by the SNMP poller. Imported assets
receive an `SNMP_COMMUNITY` value from the room `name` in the layout YAML.

The SNMP panel polls the local simulator at `127.0.0.1:1161` immediately when
the SNMP view is selected, or when the refresh button is clicked.

It SNMP implementation uses SNMP v2c, with each asset's `SNMP` name, lowercased, and the room name as the community string prefix (for example, `DemoColo-01/tora01a`).


The PyVista display reflects SNMP temperature readings:
- green from 0°C to below 38°C
- yellow from 38°C to below 70°C
- red for readings at or above 70°C or with no usable reading


### datadisplay.py

Builds the asset dashboard, Plotly charts, feed and rack capacity toggles, room summary table, and PyVista/Panel integration.


### snmpdisplay.py

Polls the SNMP simulator, parses the data, builds polling history charts, and manages refreshes.


### display.py

Constructs the room, racks, and asset in PyVista.

Use left click to rotate the view.  Use mouse wheel/right click to zoom.

Use shift-left click to pan.


### z_up_interaction.js

Fixes PyVista behaviour for desired 'turntable' rotating and turning interaction style.

## Running on a VM

[ document the fix for the osmesa.dll problem on VMs here ]
