import { BaseProvider, getOpenAILikeModel } from '~/lib/modules/llm/base-provider';
import type { ModelInfo } from '~/lib/modules/llm/types';
import type { IProviderSetting } from '~/types/model';
import type { LanguageModelV1 } from 'ai';

export default class CloudflareProvider extends BaseProvider {
  name = 'Cloudflare';
  getApiKeyLink = 'https://dash.cloudflare.com/profile/api-tokens';
  labelForGetApiKey = 'Get Cloudflare API Token';

  config = {
    baseUrlKey: 'CLOUDFLARE_API_BASE_URL',
    apiTokenKey: 'CLOUDFLARE_API_KEY',
  };

  // Requires account ID in base URL: https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1
  defaultBaseUrl = '';

  staticModels: ModelInfo[] = [
    {
      name: '@cf/meta/llama-3.1-8b-instruct',
      label: 'Llama 3.1 8B (Cloudflare Workers AI)',
      provider: 'Cloudflare',
      maxTokenAllowed: 32000,
    },
    {
      name: '@cf/meta/llama-3.1-70b-instruct',
      label: 'Llama 3.1 70B (Cloudflare Workers AI)',
      provider: 'Cloudflare',
      maxTokenAllowed: 32000,
    },
    {
      name: '@cf/meta/llama-3-8b-instruct',
      label: 'Llama 3 8B (Cloudflare Workers AI)',
      provider: 'Cloudflare',
      maxTokenAllowed: 32000,
    },
    {
      name: '@cf/mistral/mistral-7b-instruct-v0.2',
      label: 'Mistral 7B (Cloudflare Workers AI)',
      provider: 'Cloudflare',
      maxTokenAllowed: 32000,
    },
    {
      name: '@cf/mistral/mistral-7b-instruct-v0.1',
      label: 'Mistral 7B v0.1 (Cloudflare Workers AI)',
      provider: 'Cloudflare',
      maxTokenAllowed: 32000,
    },
    {
      name: '@hf/mistralai/mistral-7b-instruct-v0.2',
      label: 'Mistral 7B HuggingFace (Cloudflare)',
      provider: 'Cloudflare',
      maxTokenAllowed: 32000,
    },
  ];

  getModelInstance(options: {
    model: string;
    serverEnv: Env;
    apiKeys?: Record<string, string>;
    providerSettings?: Record<string, IProviderSetting>;
  }): LanguageModelV1 {
    const { model, serverEnv, apiKeys, providerSettings } = options;
    const envRecord = this.convertEnvToRecord(serverEnv);

    const { baseUrl, apiKey } = this.getProviderBaseUrlAndKey({
      apiKeys,
      providerSettings: providerSettings?.[this.name],
      serverEnv: envRecord,
      defaultBaseUrlKey: 'CLOUDFLARE_API_BASE_URL',
      defaultApiTokenKey: 'CLOUDFLARE_API_KEY',
    });

    if (!baseUrl) {
      throw new Error(
        `Missing CLOUDFLARE_API_BASE_URL. Format: https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1`,
      );
    }

    if (!apiKey) {
      throw new Error(`Missing Cloudflare API key`);
    }

    return getOpenAILikeModel(baseUrl, apiKey, model);
  }
}
