from pathlib import Path
print(Path('generate.sql').read_text())
print("SET preserve_insertion_order=true;")
print("""CREATE TEMP TABLE whole AS SELECT *, (row_number() OVER (ORDER BY customer_id,day_id,cents)-1)//737280 AS file_id FROM read_parquet('/bench/sales/*.parquet');""")
for n in range(16):
    orig=f"read_parquet('/bench/sales/part{n:02}.parquet')"
    for name,src in dict(dispersed=orig,bygroup=orig+" ORDER BY day_id,customer_id",byfile=orig+" ORDER BY customer_id",bykey=f"whole WHERE file_id={n} ORDER BY customer_id").items():
        print(f"""COPY (SELECT customer_id,cents FROM {src}) TO '/bench/{name}/part{n:02}.parquet' (FORMAT PARQUET, COMPRESSION uncompressed, DICTIONARY_SIZE_LIMIT 0, PARQUET_VERSION v1, ROW_GROUP_SIZE 122880);""")
for name in ('dispersed','bygroup','byfile','bykey'):
    path=f"'/bench/{name}/*.parquet'"
    print(f"SELECT '{name}',count(*),sum(num_rows),sum(num_row_groups),sum(file_size_bytes) FROM parquet_file_metadata({path});")
    print(f"SELECT DISTINCT encodings,compression,row_group_num_rows FROM parquet_metadata({path});")
    print(f"SELECT count(*) AS unmatched FROM (SELECT customer_id,cents FROM read_parquet('/bench/sales/*.parquet') EXCEPT ALL SELECT customer_id,cents FROM read_parquet({path}));")
    print(f"SELECT sum(n) AS unique_per_file FROM (SELECT filename,count(DISTINCT customer_id) n FROM read_parquet({path},filename=true) GROUP BY filename);")
    print(f"SELECT sum(n) AS unique_per_rg FROM (SELECT filename,file_row_number//122880 rg,count(DISTINCT customer_id) n FROM read_parquet({path},filename=true,file_row_number=true) GROUP BY filename,rg);")
