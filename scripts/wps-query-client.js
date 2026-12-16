'use strict';

/**
 * WPS 快查（ksenquiry）协议客户端
 * 纯 HTTP 协议实现：WPS-2 签名 + AES-128-OFB 请求/响应加解密
 *
 * 用法（CLI）:
 *   node scripts/wps-query-client.js <shareId> <value> [pageSize]
 * 用法（模块）:
 *   const { createClient } = require('./wps-query-client');
 *   const client = createClient();
 *   const rows = await client.queryByValue('XGzJNOvU', 'banner01');
 */

const crypto = require('crypto');

const BASE = 'https://f-api.wps.cn';
// 由前端常量做凯撒位移 -4 得到（等价于 getKsformKA / getTableId）
const SIGN_K = 'ptkAOFdsOFbvm9qQR50IHmVIUMcSSw3vsQh';
const SIGN_B = 'REFORM202006166U9R63MRV';

const md5 = (s) => crypto.createHash('md5').update(s).digest('hex');
const sha1 = (s) => crypto.createHash('sha1').update(s).digest('hex');

function decryptResp(bodyB64, ivB64, keyB64) {
  const decipher = crypto.createDecipheriv(
    'aes-128-ofb',
    Buffer.from(keyB64, 'base64'),
    Buffer.from(ivB64, 'base64')
  );
  decipher.setAutoPadding(false);
  const text = Buffer.concat([
    decipher.update(Buffer.from(bodyB64, 'base64')),
    decipher.final(),
  ]).toString('utf8');
  return JSON.parse(text);
}

function encryptBody(obj, keyB64) {
  const iv = crypto.randomBytes(16);
  const cipher = crypto.createCipheriv('aes-128-ofb', Buffer.from(keyB64, 'base64'), iv);
  cipher.setAutoPadding(false);
  const data = Buffer.concat([
    cipher.update(Buffer.from(JSON.stringify(obj), 'utf8')),
    cipher.final(),
  ]).toString('base64');
  return { data, iv: iv.toString('base64') };
}

async function fetchWithRetry(url, options, retries = 2) {
  let lastErr;
  for (let i = 0; i <= retries; i++) {
    try {
      return await fetch(url, { ...options, signal: AbortSignal.timeout(20000) });
    } catch (err) {
      lastErr = err;
      if (i < retries) await new Promise((r) => setTimeout(r, 800 * (i + 1)));
    }
  }
  throw lastErr;
}

function createClient() {
  let aesKey = null;
  let keyPromise = null;

  async function request(method, path, { body, encrypt = true, headers: extraHeaders = {} } = {}) {
    const date = String(Date.now());
    const contentMd5 = md5(path);
    const headers = {
      accept: 'application/json, text/plain, */*',
      'content-type': 'application/json; charset=utf-8',
      'x-date': date,
      'content-md5': contentMd5,
      authorization: `WPS-2:${SIGN_B}:${sha1(SIGN_K + contentMd5 + date)}`,
      origin: 'https://web.wps.cn',
      referer: 'https://web.wps.cn/',
      ...extraHeaders,
    };

    let payload;
    if (encrypt) headers['x-encrypt-alg'] = 'aes-128-ofb';
    if (method !== 'GET' && body !== undefined) {
      if (encrypt) {
        const enc = encryptBody(body, aesKey);
        payload = enc.data;
        headers['x-encrypt-iv'] = enc.iv;
      } else {
        payload = JSON.stringify(body);
      }
    }

    const res = await fetchWithRetry(BASE + path, { method, headers, body: payload });
    const text = await res.text();
    const iv = res.headers.get('x-encrypt-iv');
    let data;
    if (iv) {
      if (!aesKey) throw new Error('响应已加密，但尚未初始化 aes_key');
      data = decryptResp(text, iv, aesKey);
    } else {
      try { data = JSON.parse(text); } catch { data = text; }
    }
    return { status: res.status, data };
  }

  /** 获取全局配置（明文），提取 encrypt.aes_key */
  async function init() {
    if (aesKey) return aesKey;
    if (!keyPromise) {
      keyPromise = (async () => {
        const { status, data } = await request('GET', '/ksenquiry/api/v3/config', { encrypt: false });
        if (status !== 200 || !data || data.code !== 0) {
          throw new Error(`获取 config 失败: HTTP ${status} ${JSON.stringify(data)}`);
        }
        aesKey = data.data.encrypt.aes_key;
        return aesKey;
      })().catch((err) => { keyPromise = null; throw err; });
    }
    return keyPromise;
  }

  /** 获取表单配置（加密响应） */
  async function getCampaign(shareId) {
    await init();
    const { status, data } = await request('GET', `/ksenquiry/api/v3/campaign/${shareId}`);
    if (data.code !== 0) throw new Error(`获取表单失败: HTTP ${status} ${JSON.stringify(data)}`);
    return data.data;
  }

  /** 提交查询条件，换取 X-Query-Token */
  async function verify(shareId, verifies) {
    await init();
    const { status, data } = await request('POST', `/ksenquiry/api/v3/campaign/${shareId}/verify`, {
      body: { verifies, captchaParam: '' },
    });
    if (data.code !== 0) throw new Error(`verify 失败: HTTP ${status} ${JSON.stringify(data)}`);
    return data.data.token;
  }

  /** 执行查询 */
  async function query(shareId, verifies, pageNum = 1, pageSize = 20) {
    const token = await verify(shareId, verifies);
    const { status, data } = await request('POST', `/ksenquiry/api/v3/campaign/${shareId}/query`, {
      body: { verifies, pageNum, pageSize },
      headers: { 'x-query-token': token },
    });
    if (data.code !== 0) throw new Error(`query 失败: HTTP ${status} ${JSON.stringify(data)}`);
    return data.data;
  }

  /** 以文本值查询（单条件等值匹配，最常见场景） */
  async function queryByValue(shareId, value, { pageNum = 1, pageSize = 20 } = {}) {
    return query(shareId, [{ item: value }], pageNum, pageSize);
  }

  return { init, getCampaign, verify, query, queryByValue };
}

module.exports = { createClient, encryptBody, decryptResp };

if (require.main === module) {
  (async () => {
    const shareId = process.argv[2];
    const value = process.argv[3];
    const pageSize = Number(process.argv[4] || 20);
    if (!shareId || !value) {
      console.error('用法: node scripts/wps-query-client.js <shareId> <value> [pageSize]');
      process.exit(1);
    }
    const client = createClient();
    const campaign = await client.getCampaign(shareId);
    console.log(`表单: ${campaign.name}`);
    const rows = await client.queryByValue(shareId, value, { pageNum: 1, pageSize });
    console.log(JSON.stringify(rows, null, 2));
  })().catch((err) => {
    console.error(err.message || err);
    process.exit(1);
  });
}
