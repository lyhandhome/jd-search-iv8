import os
import time
import json
import hashlib
from curl_cffi import requests

headers = {
    "accept": "application/json, text/plain, */*",
    "accept-language": "zh-CN,zh;q=0.9",
    "cache-control": "no-cache",
    "origin": "https://search.jd.com",
    "pragma": "no-cache",
    "priority": "u=1, i",
    "referer": "https://search.jd.com/Search?keyword=%E7%94%B5%E8%84%91&enc=utf-8&pvid=a128f88d0b0b440993eaf7073983012f",
    "sec-ch-ua": "\"Chromium\";v=\"142\", \"Google Chrome\";v=\"142\", \"Not_A Brand\";v=\"99\"",
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": "\"Windows\"",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-site",
    "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36",
    "x-referer-page": "https://search.jd.com/Search",
    "x-rp-client": "h5_1.0.0"
}
cookies = {
    "shshshfpa": "9835936b-8149-b136-c23e-ea64c7d25929-1726814902",
    "shshshfpx": "9835936b-8149-b136-c23e-ea64c7d25929-1726814902",
    "__jdu": "17605434962031847909251",
    "unpl": "JF8EAKZnNSttUUpQVR4LT0YYSV9RW10BHB8AbjQDVl1YG1BWS1ZPG0d7XlVdWhRKFx9uZxRUVFNIVA4ZBCsSEXtdVV9cCU4fAWdvNVRZWExVBBsLHRcge15Ublw4SxEEbmMAVlhQTFcEGQISFxZDXFxdWQh7FjNvbwJkbWhLVQ0cBB8XFE1cZF9tCXtcbW4qBVJaWU9RBx4KHBERSV1dW1sASh8Aa2c1VW1b",
    "areaId": "28",
    "PCSYCityID": "CN_620000_620700_0",
    "pinId": "r4SvTBcbOnFLDrNeTbHrwQ",
    "pin": "jd_INEfyMefDDZM",
    "unick": "HandHome18",
    "ceshi3.com": "000",
    "_tp": "m2s%2FdLO5F7%2B5SH5Z3aQhCA%3D%3D",
    "_pst": "jd_INEfyMefDDZM",
    "ipLoc-djd": "28-2549-2550-17834",
    "__jdv": "76161171|lianmeng__10__c.duomai.com|t_1000049399_1516001874|jingfen|805a48ee9334418f920b7311a5baee8f|1767263002432",
    "cn": "4",
    "3AB9D23F7A4B3CSS": "jdd03OC4WZSDYJVO3X3GVX7QETKV6LHW7WRX4JMV5UMOB4DQHB3U7IVLGCUWGQDC7GFZA57XT2N4F2G4DK6UYJ7MSW4XQGUAAAAM3PGHMWPIAAAAAC7USPADHAYSUKIX",
    "_gia_d": "1",
    "wlfstk_smdl": "6b645r43lm8yjh20ulgtvw1lbg8ejd7q",
    "TrackID": "1Q4pWNe9LN0EGfND8lrKYNiYjRdPCZ5TwkyN2HtW7A4uzdwk4MfAo6DN5rch1Jg3JS7vFkkzKd25yjQX25egK6HugXKHjqr-4zjA78ruRytA",
    "thor": "FF789C5F1EFFC42403A620074B6E8AE69E67BC962F8526F41E4543E6BBCF31BA0AFC55F136DE4CE0ED4A9BD1A63880D74596B861AAAD9ADE07351BF39AB26612C0C7F480F435FB07C49489FC326A7A73C08EFBAC6C8E227A5E941DB17C2E02327697AA7853F2BAEBD21E6D1B6503270AFAB38859FE64680DFDD32841D2D56A25F25C148A7EFF7E80C1B6782D5F21556246B6D00248C4743450CA4A353B59C17B",
    "light_key": "AASBKE7rOxgWQziEhC_QY6yaUEmN5FIq2WkpIEckmo3xWlx67CovnAMrG62sZHqfl5wtL8cD",
    "__jda": "143920055.17605434962031847909251.1760543333.1767262894.1767270036.3",
    "__jdc": "143920055",
    "__jdb": "143920055.18.17605434962031847909251|3.1767270036",
    "flash": "3_jIzl659hKYxWt-uYs4iooQ15uBlcP52uZHKVEGuzgGyWLwWhUC86P6ykyQcPgMvP-x3Pj_K7n0EbfZX6bk7XH7W2KgVYh6IAKQ_MgmdYYgQhFQo6Do0gV9k5gcZbaYgdCA7bvJGpF_NvtfiOfo5UhUXfg4aif-sq7AA4_S4fYxx0LCBAq2Bm",
    "shshshfpb": "BApXW796Hev5Awz17cw5fgnD3gxN8FOjzBmTATi1o9xJ1PdZfQq_4txzyoS78F6JJXsmBOannsaxlJe43uPlb4I8qMQqw_Vcegiw",
    "3AB9D23F7A4B3C9B": "OC4WZSDYJVO3X3GVX7QETKV6LHW7WRX4JMV5UMOB4DQHB3U7IVLGCUWGQDC7GFZA57XT2N4F2G4DK6UYJ7MSW4XQGU",
    "sdtoken": "AAbEsBpEIOVjqTAKCQtvQu17CfSDz_PsHXyg9ZQwg-ep6ntBWke3BBoTncCMP9tlHhT5lzoNfDlcLWZTI9vkMdjNZc_yWlP7tKZ0LVHmSeWVQCEISa-ibEfjxy5UvJxRrRJfRmLz2MHZ_OlbUHibOd_dI7XR4wt_2E7o23iF3mxXSNvAiKDl9MrBvy7gOI_-IJb0FZYmNi0DqKG6KlgfxQ"
}



def sha256_hash(data):
    hash_obj = hashlib.sha256(data.encode('utf-8'))
    return hash_obj.hexdigest()


url = "https://api.m.jd.com/api"

jd_params = {
    "enc": "utf-8",
    "pvid": "ecd79c13d7dd458ab8293861ceb70f6a",
    "area": "1_72_55653_0",
    "page": 1,
    "new_interval": True,
    "s": 49
}

paramsH5sign = {
    'appid': 'search-pc-java',
    'functionId': "pc_search_searchWare",
    'client': 'pc',
    'clientVersion': '1.0.0',
    't': str(int(time.time() * 1000)),
    'body': sha256_hash(json.dumps(jd_params))
}

response = requests.post("localhost:5000/api/data", json={"params": paramsH5sign})

h5st_info = response.json()["result"]
params = {
    "appid": "search-pc-java",
    "t": [
        str(int(time.time() * 1000))
    ],
    "client": "pc",
    "clientVersion": "1.0.0",
    "uuid": "1745841960334352365307",
    "keyword": "口红",  # 可以换成其他的商品关键字
    "functionId": "pc_search_getShopAndWare",
    "body": jd_params,  # 接口请求的body为明文
    "x-api-eid-token": "jdd03QJJ7DOUYP7T5O2IKSRFQANXZJYHALCU3ECRYXYVSULUXN7DODVWDAGUVYK2WLOTISQ3XQ7U7G5PP57CC2QFRLQFA5AAAAAMYYUR7TVIAAAAACORWVTOFTVSAUQX",
    "h5st": h5st_info["h5st"]
}
response = requests.get(url, headers=headers, cookies=cookies, params=params, impersonate='chrome101')

print(response.text)
print(response)
