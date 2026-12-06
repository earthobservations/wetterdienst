| `aggregation` | meaning |
| --- | --- |
| `instant` | A single reading, not a statistic over a window (a mean over at most 5 minutes counts as a reading, GH-2660). The description of the row says when it was taken, and the timestamp position where the timestamp sits. |
| `mean` | The mean over the interval or over the window the name states. |
| `max` | The largest value over the interval or over the window the name states. |
| `min` | The smallest value over the interval or over the window the name states. |
| `sum` | The total accumulated over the interval or window, or the sum of the daily values of a quantity that has no unit of its own as a sum; includes the totals by nature (amounts, durations, energies, degree-days). |
| `count` | A number of days, hours or events in the interval. |
| `mean_of_max` | The mean over the days of the interval of the daily maximum. |
| `mean_of_min` | The mean over the days of the interval of the daily minimum. |
| `probability` | The probability that an event happens within the window, a forecast. |
| `occurrence` | Whether an event happened at least once in the interval, a 0/1 flag. |
| `date` | The day on which an event happened, as a day count. |
| `change` | The difference between the end and the start of the window. |
| `uncertainty` | An estimate of the error of another quantity, no statistic of the quantity itself. |
| `code` | A coded, classified or derived value to which no statistic applies. |
| `at_max` | The value of a quantity at the time another quantity reached its maximum, as the direction of the top gust. |
