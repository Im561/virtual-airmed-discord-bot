# Mission Sheet Format

The current bot already supports the mission sheets you shared.

Recommended header row:

```csv
#,Incident Type,Location,Coordinates (DMS),Patients,Patient Injuries / Presentation,Transport Destination,Transport Rationale,Assigned To,Discord User ID,Status
```

Alternate supported header row:

```csv
#,Incident Type,Location,Coordinates (DMS),Patients,Injuries / Complaints,Recommended Transport Destination,FAA Helipad ID,Clinical Rationale
```

Optional extra columns:

```csv
Aircraft,Base,Duration,Priority,Return Airport
```

Coordinate examples that work:

```text
30°40'48.4" N, 98°14'29.0" W
30°25'18"N 095°28'42"W
30.680111,-98.241389
```
