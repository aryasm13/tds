WITH y AS (
  SELECT state_id, district_id, state, district,
         MAX(CASE WHEN year = 1998 THEN pm25_mean_ug_m3 END) AS pm25_1998,
         MAX(CASE WHEN year = 2020 THEN pm25_mean_ug_m3 END) AS pm25_2020
  FROM pollution
  GROUP BY state_id, district_id, state, district
)
SELECT COUNT(*) AS districts,
       SUM(CASE WHEN pm25_2020 > pm25_1998 THEN 1 ELSE 0 END) AS higher_in_2020,
       SUM(CASE WHEN pm25_2020 < pm25_1998 THEN 1 ELSE 0 END) AS lower_in_2020,
       STRING_AGG(CASE WHEN pm25_2020 < pm25_1998
                       THEN district || ' (' || state || '): ' || ROUND(pm25_1998, 1) || ' -> ' || ROUND(pm25_2020, 1) END, '; ') AS cleaner_districts,
       ROUND(MEDIAN(pm25_1998), 1) AS median_1998_ug_m3,
       ROUND(MEDIAN(pm25_2020), 1) AS median_2020_ug_m3,
       SUM(CASE WHEN pm25_1998 <= 40 THEN 1 ELSE 0 END) AS at_or_below_40_in_1998,
       SUM(CASE WHEN pm25_2020 <= 40 THEN 1 ELSE 0 END) AS at_or_below_40_in_2020
FROM y;
