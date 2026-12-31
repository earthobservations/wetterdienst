import type { CompareMethodTexts } from './types'

export const compareMethod: CompareMethodTexts = {
  title: 'Comparing stations or places',
  summary: 'The comparison puts two to four stations side by side over the years they share, and says what differs besides the weather. It has two sources, which are not mixed: the monthly values of the German Weather Service (DWD) for Germany, which it starts with, and months made from NOAA\'s daily values for stations anywhere. It adjusts no value for height. For a place in Germany it can also calculate an estimate at the place itself, which is always marked as one. What follows is about DWD\'s values unless it says otherwise; the part Worldwide says what differs there.',
  sections: [
    {
      id: 'compare-data',
      title: 'The data',
      paragraphs: [
        'For Germany, seven measures, all DWD\'s own monthly values: the mean of the daily mean, the daily maximum and the daily minimum of the air temperature, the precipitation, the duration of sunshine, and the number of frost days and of summer days. The page asks the server for them as groups of one year and one month and takes a month\'s value only where the group is complete: a month that is missing, or that the data marks as incomplete, is a gap. The values are in the units the server uses by default: degrees Celsius, millimetres, hours and days.',
      ],
    },
    {
      id: 'compare-place',
      title: 'A place',
      paragraphs: [
        'A place is no station and has no measurements of its own. Where you choose a place, or use your position, the closest station within {reach} km that still reports and whose record covers at least {min} full years of the years you ask for stands for it, and the page names it with its distance and its height. Where a closer station was passed over because its record is too short, the page says so and names it; where no station within reach has enough years, the closest is used and most of its figures are missing, which the page says. The record is judged by the temperatures and the counts of frost and summer days: a station with a longer record of rain is not taken for one that has the years. A station you choose from the list under the place, or a link names, is never replaced when the years change. For a place with no station within reach the page says so, names the nearest one and does not use it. You can choose another of the stations near the place. A station may lack one of the seven measures over the years you ask for: its row then has no figure.',
      ],
    },
    {
      id: 'compare-estimate',
      title: 'An estimate for a place',
      paragraphs: [
        'For a place in Germany you can choose \'Estimate for this place\' in place of \'Closest station\', which stays the default. The server then interpolates DWD\'s monthly values of the stations up to {radius} km around the place at the place itself. Nothing is measured there, and the page marks such a side as an estimate and lists the stations it used; which of them count changes from month to month. Where a station lies within 1 km and has a value, the estimate is that station\'s value. Temperatures, precipitation and sunshine are estimated; frost days and summer days are not, as counts of days cannot be interpolated. Where the stations do not lie all around the place, as often on a coast or at a border, there is no estimate.',
        'The height of a place is not known to the page, so no value is corrected for height. Where the stations used stand more than {warn} m apart in height, the page warns. In deep valleys and on mountains the temperature of an estimate can be off by several degrees.',
        'How far off it is was measured with 43 DWD stations (20 chosen for their height and surroundings, 24 drawn at random, one in both), each left out in turn: the estimate at its position, made without a height, was compared with its own values of 1991 to 2020. 31 of them could be compared in this way. Of the other 12, 6 had no estimate for at least 20 full years (3 of those none at all), 4 had no other station with a long enough record to compare with, and 2 had too short a record themselves. The median error of the mean temperature of the year was 0.4 K, against 0.5 K for the closest other station; the largest was 6.9 K, at Garmisch-Partenkirchen in its valley, where the closest other station, the Zugspitze, was 11.5 K off. The median error of the total precipitation of the year was 56 mm (7.7 %), against 95 mm for the closest other station; the largest was 635 mm. On the five mountain tops among them the estimate was worse than the closest station: a median of 2.6 K against 1.6 K. A station is not a town, and the daily maximum, the daily minimum and sunshine were not measured this way.',
      ],
    },
    {
      id: 'compare-years',
      title: 'Which years count',
      paragraphs: [
        'A year counts for a measure only if every station compared has a value for all twelve of its months. A month that is missing at one station takes the year out for all, so the year and every one of its months rest on the same years. Each measure is counted on its own: one can have fewer years than another, and its row says how many. The years named in the heading are the most any measure has. Frost days and summer days beside an estimate are not part of this: they are counted over the years of the stations alone, and their row says how many where that differs. A station added to two can therefore only take years away: the page then says how many the first two share and how many are left with each station added.',
        'This is stricter than the rules of the World Meteorological Organization for a climate normal, which allow some missing values. It is easy to state and the count is shown. Loosening it would be a decision of its own.',
      ],
    },
    {
      id: 'compare-figures',
      title: 'The figures',
      paragraphs: [
        'The figure of a year is made from its twelve months. For a temperature it is the mean of the twelve monthly means, each month counting as much as any other, which is how DWD makes its own annual values. For precipitation, sunshine duration, frost days and summer days it is the sum of the twelve months. The figure of a station is the mean of its yearly figures over the shared years, and the figure of a month the mean of that month over the same years.',
        'One side is the reference, A unless you choose another, and each other side shows its difference from it: its figure minus the reference\'s. With two sides that is B − A. A difference is made from the numbers before they are rounded, so it is the mean of the yearly differences over the shared years. It is given only over data all stations have: a missing value is never taken for zero. A difference of temperatures is a number of kelvin.',
      ],
    },
    {
      id: 'compare-few',
      title: 'When there is no figure',
      paragraphs: [
        'A figure needs at least {min} shared years. With fewer, the table shows a dash and the page says how many shared years there are. Where one of three or four sides takes the years away, the page names it and offers to compare without it: no number is made of fewer. The standard years are the climate normal 1991 to 2020. You can choose others, at least {min} and at most {max} years; the running year is never complete and is never counted.',
      ],
    },
    {
      id: 'compare-worldwide',
      title: 'Worldwide, with NOAA\'s GHCN',
      paragraphs: [
        'With the source Worldwide, the stations are those of NOAA\'s Global Historical Climatology Network, daily. NOAA gives daily values, so wetterdienst makes the months itself, by the rules of the World Meteorological Organization for climate normals (WMO-No. 1203, section 4.4). A month of a mean temperature or a count of days is used if at most 10 days are missing and no more than 4 in a row. A count of days is scaled from the days observed to the days of the month: 7 frost days in 21 observed days of a 30-day month count as 10. A precipitation total needs every day.',
        'The figure of a month is the mean of that month over the years in which all stations have it, which must be at least 80 % of the years asked for, 24 of 30. The figure of a year is made from the twelve monthly figures. A frost day has a minimum below 0 °C, a summer day a maximum of 25 °C or more.',
        'There is no sunshine, which few stations record, and no mean temperature is estimated from the daily extremes. A value that NOAA\'s quality control has flagged as suspect counts as missing.',
        'A place, or your position, stands for the closest station within 50 km that still reports and whose record is long enough for the years asked for. The closest such station with a number of the World Meteorological Organization, which marks a weather station, is taken instead if its height differs from that of the closest station of all by at most 150 m, or by no more than the other one\'s; where no record is long enough, the closest station is used. NOAA\'s list gives the first and last year of a station for any measurement, not for each, so a station may turn out to have no temperatures.',
      ],
    },
    {
      id: 'compare-limits',
      title: 'What is not done',
      paragraphs: [
        'No value is adjusted for height or surroundings: the places are at their heights, and the page tells the difference. It adds the rule of thumb that the air is about 0.65 K cooler for every 100 m of height, as a rule and not as a correction; it is wrong in inversions and in valleys. The page does not say which place is warmer or wetter, it gives the numbers and their basis.',
        'Moves of a station and changes of instruments are not looked at, and the values are as DWD publishes them, not homogenised: a step in a record can be a move. The page is no statistical test of whether places differ.',
      ],
    },
  ],
}
