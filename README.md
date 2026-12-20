# ICT Digital Twin tool 
## Running the application

Install the packages listed in `requirements.txt`, then run:

```console
python main.py
```

The application opens in your default browser.

Upload the room YAML, asset CSV, and model-details CSV on the main page.


## Input file requirements
### Room Layout (YAML)

Specifies room dimensions and power details

```yaml
room:
  name: room name  (and SNMP community string)
  width: width in metres
  length: length in metres
  height: height in metres

power:
  feed_a_voltage: Feed Voltage in volts
  feed_a_capacity: Feed capacity in watts
  feed_b_voltage: Feed Voltage in volts
  feed_b_capacity: Feed capacity in watts
```

For multiple feeds serving the same row, put the feed number in the row name.
The row's total feed capacity is the sum of its feeds.  

```yaml
power:
  feed_a1_capacity: 40000
  feed_a2_capacity: 40000
  feed_b1_capacity: 40000
  feed_b2_capacity: 40000
```

### Asset Data

A CSV file with the following columns:  
```INDEX  NAME  ROW  RACK  RACK_UNIT  MODELNO  SNMP```

This is the asset database arranged into ROWs and RACKs. `SNMP` must contain
the device's resolvable hostname for SNMP polling. The imported asset data also
includes `SNMP_COMMUNITY`, populated from the room's `name` in the YAML file.


### Asset details

A CSV file with the following columns:  
```MODELNO  SIZE  POWERLOAD  AIRFLOW  DIRECTION  FUNCTION```

This is the model detail database to provide device charactestics.

####

The summary table at the bottom of the asset dashboard reports total configured
room feed capacity, total asset power load, and required cooling airflow in CFM.
Cooling airflow is calculated from the total IT load in kW using
`(IT Load in kW / 14.534688 * 3600) / 1.699`.
