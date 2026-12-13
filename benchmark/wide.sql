SET threads=3;
SET memory_limit='1900MB';
COPY (SELECT (i % 6400000)::INTEGER AS customer_id,
             (1 + hash(i + 20000000) % 10000)::INTEGER AS cents
      FROM range(12800000) t(i) ORDER BY hash(i),i)
TO '/bench/wide/part.parquet' (FORMAT PARQUET, COMPRESSION uncompressed, DICTIONARY_SIZE_LIMIT 0, PARQUET_VERSION v1, ROW_GROUP_SIZE 122880);
CREATE TEMP VIEW many AS FROM read_parquet('/bench/wide/*.parquet');
SELECT count(*), count(DISTINCT customer_id), sum(cents) FROM many;
SELECT customer_id,sum(cents) AS revenue FROM many GROUP BY customer_id ORDER BY revenue DESC,customer_id LIMIT 10;
