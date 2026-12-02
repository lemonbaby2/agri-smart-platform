import { createWorkBuddyCloud } from '@tencent-ai/workbuddy-cloud-sdk'

// 由 WorkBuddy 云服务 publicConfig 提供，可随前端一起发布（不含密钥）。
// endpoint 必须与站点发布域名一致：云端服务端会做 Origin 精确校验。
export const CLOUD_ENDPOINT = 'https://brics-agent-prep.app.workbuddy.host'
export const CLOUD_PUBLISHABLE_KEY = 'wbpk_u37I2e1T8DWaKlHaTzz11y_qSZRF1iSOPtZo285z4qJW7Cw4wdfEdAe'
export const CLOUD_OAUTH_RELAY = 'https://www.workbuddy.cn/v2/as/genie-baas/oauth'

let client = null

export function getCloud() {
  if (client) return client
  client = createWorkBuddyCloud({
    endpoint: CLOUD_ENDPOINT,
    publishableKey: CLOUD_PUBLISHABLE_KEY,
    oauthRelayBaseUrl: CLOUD_OAUTH_RELAY
  })
  return client
}

export default getCloud
