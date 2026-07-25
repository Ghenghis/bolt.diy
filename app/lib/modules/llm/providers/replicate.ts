import { BaseProvider, getOpenAILikeModel } from '~/lib/modules/llm/base-provider';
import type { ModelInfo } from '~/lib/modules/llm/types';
import type { IProviderSetting } from '~/types/model';
import type { LanguageModelV1 } from 'ai';

export default class ReplicateProvider extends BaseProvider {
  name = 'Replicate';
  getApiKeyLink = 'https://replicate.com/account/api-tokens';
  labelForGetApiKey = 'Get Replicate API Token';

  config = {
    baseUrlKey: 'REPLICATE_API_BASE_URL',
    apiTokenKey: 'REPLICATE_API_KEY',
  };

  defaultBaseUrl = 'https://openai-proxy.replicate.com/v1';

  staticModels: ModelInfo[] = [
    {
      name: 'meta/llama-2-70b-chat',
      label: 'Llama 2 70B Chat (Replicate)',
      provider: 'Replicate',
      maxTokenAllowed: 4096,
    },
    {
      name: 'meta/llama-3-70b-instruct',
      label: 'Llama 3 70B Instruct (Replicate)',
      provider: 'Replicate',
      maxTokenAllowed: 8000,
    },
    {
      name: 'mistralai/mixtral-8x7b-instruct-v0.1',
      label: 'Mixtral 8x7B Instruct (Replicate)',
      provider: 'Replicate',
      maxTokenAllowed: 32000,
    },
    {
      name: 'meta/llama-3-8b-instruct',
      label: 'Llama 3 8B Instruct (Replicate)',
      provider: 'Replicate',
      maxTokenAllowed: 8000,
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
      defaultBaseUrlKey: 'REPLICATE_API_BASE_URL',
      defaultApiTokenKey: 'REPLICATE_API_KEY',
    });

    if (!apiKey) {
      throw new Error(`Missing Replicate API key`);
    }

    return getOpenAILikeModel(baseUrl || this.defaultBaseUrl, apiKey, model);
  }
}
