| `timestamp_position` | meaning |
| --- | --- |
| `instant` | The timestamp is when the value was observed. |
| `start` | The timestamp is the start of the row's interval. What the value is is its `aggregation`; when a single reading in the interval was taken, its description states. A stamp the library builds itself (the first day of a month, a year or a reference year) is `start`. |
| `end` | The timestamp is the end of the row's interval. What the value is is its `aggregation`; when a single reading in the interval was taken, its description states. |
| `middle` | The timestamp is the middle of the row's interval. What the value is is its `aggregation`; when a single reading in the interval was taken, its description states. |
