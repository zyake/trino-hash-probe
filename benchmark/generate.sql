SET threads=4; SET memory_limit='2GB';
COPY (SELECT i::INTEGER AS customer_id, (i % 32)::INTEGER AS region
FROM range(100000) a(i)) TO '/bench/customers/part.parquet' (FORMAT PARQUET, COMPRESSION SNAPPY);
COPY (SELECT (i // 122880)::INTEGER AS day_id,
      (hash(i) % 100000)::INTEGER AS customer_id,
      (1 + hash(i + 20000000) % 10000)::INTEGER AS cents
      FROM range(0, 737280) a(i))
      TO '/bench/sales/part00.parquet' (FORMAT PARQUET, ROW_GROUP_SIZE 122880, COMPRESSION SNAPPY);
COPY (SELECT (i // 122880)::INTEGER AS day_id,
      (hash(i) % 100000)::INTEGER AS customer_id,
      (1 + hash(i + 20000000) % 10000)::INTEGER AS cents
      FROM range(737280, 1474560) a(i))
      TO '/bench/sales/part01.parquet' (FORMAT PARQUET, ROW_GROUP_SIZE 122880, COMPRESSION SNAPPY);
COPY (SELECT (i // 122880)::INTEGER AS day_id,
      (hash(i) % 100000)::INTEGER AS customer_id,
      (1 + hash(i + 20000000) % 10000)::INTEGER AS cents
      FROM range(1474560, 2211840) a(i))
      TO '/bench/sales/part02.parquet' (FORMAT PARQUET, ROW_GROUP_SIZE 122880, COMPRESSION SNAPPY);
COPY (SELECT (i // 122880)::INTEGER AS day_id,
      (hash(i) % 100000)::INTEGER AS customer_id,
      (1 + hash(i + 20000000) % 10000)::INTEGER AS cents
      FROM range(2211840, 2949120) a(i))
      TO '/bench/sales/part03.parquet' (FORMAT PARQUET, ROW_GROUP_SIZE 122880, COMPRESSION SNAPPY);
COPY (SELECT (i // 122880)::INTEGER AS day_id,
      (hash(i) % 100000)::INTEGER AS customer_id,
      (1 + hash(i + 20000000) % 10000)::INTEGER AS cents
      FROM range(2949120, 3686400) a(i))
      TO '/bench/sales/part04.parquet' (FORMAT PARQUET, ROW_GROUP_SIZE 122880, COMPRESSION SNAPPY);
COPY (SELECT (i // 122880)::INTEGER AS day_id,
      (hash(i) % 100000)::INTEGER AS customer_id,
      (1 + hash(i + 20000000) % 10000)::INTEGER AS cents
      FROM range(3686400, 4423680) a(i))
      TO '/bench/sales/part05.parquet' (FORMAT PARQUET, ROW_GROUP_SIZE 122880, COMPRESSION SNAPPY);
COPY (SELECT (i // 122880)::INTEGER AS day_id,
      (hash(i) % 100000)::INTEGER AS customer_id,
      (1 + hash(i + 20000000) % 10000)::INTEGER AS cents
      FROM range(4423680, 5160960) a(i))
      TO '/bench/sales/part06.parquet' (FORMAT PARQUET, ROW_GROUP_SIZE 122880, COMPRESSION SNAPPY);
COPY (SELECT (i // 122880)::INTEGER AS day_id,
      (hash(i) % 100000)::INTEGER AS customer_id,
      (1 + hash(i + 20000000) % 10000)::INTEGER AS cents
      FROM range(5160960, 5898240) a(i))
      TO '/bench/sales/part07.parquet' (FORMAT PARQUET, ROW_GROUP_SIZE 122880, COMPRESSION SNAPPY);
COPY (SELECT (i // 122880)::INTEGER AS day_id,
      (hash(i) % 100000)::INTEGER AS customer_id,
      (1 + hash(i + 20000000) % 10000)::INTEGER AS cents
      FROM range(5898240, 6635520) a(i))
      TO '/bench/sales/part08.parquet' (FORMAT PARQUET, ROW_GROUP_SIZE 122880, COMPRESSION SNAPPY);
COPY (SELECT (i // 122880)::INTEGER AS day_id,
      (hash(i) % 100000)::INTEGER AS customer_id,
      (1 + hash(i + 20000000) % 10000)::INTEGER AS cents
      FROM range(6635520, 7372800) a(i))
      TO '/bench/sales/part09.parquet' (FORMAT PARQUET, ROW_GROUP_SIZE 122880, COMPRESSION SNAPPY);
COPY (SELECT (i // 122880)::INTEGER AS day_id,
      (hash(i) % 100000)::INTEGER AS customer_id,
      (1 + hash(i + 20000000) % 10000)::INTEGER AS cents
      FROM range(7372800, 8110080) a(i))
      TO '/bench/sales/part10.parquet' (FORMAT PARQUET, ROW_GROUP_SIZE 122880, COMPRESSION SNAPPY);
COPY (SELECT (i // 122880)::INTEGER AS day_id,
      (hash(i) % 100000)::INTEGER AS customer_id,
      (1 + hash(i + 20000000) % 10000)::INTEGER AS cents
      FROM range(8110080, 8847360) a(i))
      TO '/bench/sales/part11.parquet' (FORMAT PARQUET, ROW_GROUP_SIZE 122880, COMPRESSION SNAPPY);
COPY (SELECT (i // 122880)::INTEGER AS day_id,
      (hash(i) % 100000)::INTEGER AS customer_id,
      (1 + hash(i + 20000000) % 10000)::INTEGER AS cents
      FROM range(8847360, 9584640) a(i))
      TO '/bench/sales/part12.parquet' (FORMAT PARQUET, ROW_GROUP_SIZE 122880, COMPRESSION SNAPPY);
COPY (SELECT (i // 122880)::INTEGER AS day_id,
      (hash(i) % 100000)::INTEGER AS customer_id,
      (1 + hash(i + 20000000) % 10000)::INTEGER AS cents
      FROM range(9584640, 10321920) a(i))
      TO '/bench/sales/part13.parquet' (FORMAT PARQUET, ROW_GROUP_SIZE 122880, COMPRESSION SNAPPY);
COPY (SELECT (i // 122880)::INTEGER AS day_id,
      (hash(i) % 100000)::INTEGER AS customer_id,
      (1 + hash(i + 20000000) % 10000)::INTEGER AS cents
      FROM range(10321920, 11059200) a(i))
      TO '/bench/sales/part14.parquet' (FORMAT PARQUET, ROW_GROUP_SIZE 122880, COMPRESSION SNAPPY);
COPY (SELECT (i // 122880)::INTEGER AS day_id,
      (hash(i) % 100000)::INTEGER AS customer_id,
      (1 + hash(i + 20000000) % 10000)::INTEGER AS cents
      FROM range(11059200, 11796480) a(i))
      TO '/bench/sales/part15.parquet' (FORMAT PARQUET, ROW_GROUP_SIZE 122880, COMPRESSION SNAPPY);
SELECT count(*), sum(num_rows), sum(num_row_groups),sum(file_size_bytes) FROM parquet_file_metadata('/bench/sales/*.parquet');
SELECT count(*), sum(num_rows), sum(num_row_groups),sum(file_size_bytes) FROM parquet_file_metadata('/bench/customers/*.parquet');
