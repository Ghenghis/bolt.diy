import { BaseProvider, getOpenAILikeModel } from '~/lib/modules/llm/base-provider';
import type { ModelInfo } from '~/lib/modules/llm/types';
import type { IProviderSetting } from '~/types/model';
import type { LanguageModelV1 } from 'ai';

export default class ScalewayProvider extends BaseProvider {
  name = 'Scaleway';
  getApiKeyLink = 'https://console.scaleway.com/';
  labelForGetApiKey = 'Get Scaleway API Key';

  config = {
    baseUrlKey: 'SCALEWAY_API_BASE_URL',
    apiTokenKey: 'SCALEWAY_API_KEY',
  };

  defaultBaseUrl = 'https://api.scaleway.ai/v1';

  staticModels: ModelInfo[] = [
    {
      name: 'llama-3.1-70b-instruct',
      label: 'Llama 3.1 70B Instruct (Scaleway)',
      provider: 'Scaleway',
      maxTokenAllowed: 128000,
    },
    {
      name: 'llama-3.1-8b-instruct',
      label: 'Llama 3.1 8B Instruct (Scaleway)',
      provider: 'Scaleway',
      maxTokenAllowed: 128000,
    },
    {
      name: 'mistral-7b-instruct-v0.3',
      label: 'Mistral 7B Instruct v0.3 (Scaleway)',
      provider: 'Scaleway',
      maxTokenAllowed: 32000,
    },
    {
      name: 'mixtral-8x7b-instruct-v0.1',
      label: 'Mixtral 8x7B Instruct (Scaleway)',
      provider: 'Scaleway',
      maxTokenAllowed: 32000,
    },
    {
      name: 'qwen2.5-32b-instruct',
      label: 'Qwen 2.5 32B Instruct (Scaleway)',
      provider: 'Scaleway',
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
      defaultBaseUrlKey: 'SCALEWAY_API_BASE_URL',
      defaultApiTokenKey: 'SCALEWAY_API_KEY',
    });

    if (!apiKey) {
      throw new Error(`Missing Scaleway API key`);
    }

    return getOpenAILikeModel(baseUrl || this.defaultBaseUrl, apiKey, model);
  }
}
