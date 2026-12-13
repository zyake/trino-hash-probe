import json, urllib.request as net, sys, time
def query(sql, option=None):
    headers={'X-Trino-User':'bench','X-Trino-Catalog':'lake','X-Trino-Schema':'bench'}
    if option: headers['X-Trino-Session']=option
    req=net.Request('http://127.0.0.1:8080/v1/statement',headers=headers,data=sql.encode())
    rows=[]
    while req:
        with net.urlopen(req, timeout=90) as res: page=json.load(res)
        if 'error' in page: raise RuntimeError(sql+' => '+page['error']['message'])
        rows.extend(page.get('data',[]))
        req=page.get('nextUri')
    return rows,page['stats']
