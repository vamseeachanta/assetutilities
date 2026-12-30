- Correction to the drilling riser input checks (#274). `annual_fatigue_damage` accepts
  positive infinity for `N_f`. Use it only when the governing method permits zero damage
  for that range under the actual loading spectrum. The variable-amplitude example now
  includes the 40 MPa range, raising annual damage from 0.030000 to 0.106106.
- The ITTC density comparison assumes zero absolute salinity anomaly when deriving
  practical salinity from absolute salinity (section 3, equations 3 and 4).
