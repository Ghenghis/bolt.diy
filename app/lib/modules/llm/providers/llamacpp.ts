import { BaseProvider, getOpenAILikeModel } from '~/lib/modules/llm/base-provider';
import type { ModelInfo } from '~/lib/modules/llm/types';
import type { IProviderSetting } from '~/types/model';
import type { LanguageModelV1 } from 'ai';

export default class LlamaCppProvider extends BaseProvider {
  name = 'LlamaCpp';
  getApiKeyLink = undefined; // Local server, no API key needed
  labelForGetApiKey = undefined;

  config = {
    baseUrlKey: 'LLAMACPP_API_BASE_URL',
    apiTokenKey: 'LLAMACPP_API_KEY',
  };

  defaultBaseUrl = 'http://localhost:8080/v1';

  staticModels: ModelInfo[] = [
    {
      name: 'local-model',
      label: 'Local Llama.cpp Model',
      provider: 'LlamaCpp',
      maxTokenAllowed: 4096,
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
      defaultBaseUrlKey: 'LLAMACPP_API_BASE_URL',
      defaultApiTokenKey: 'LLAMACPP_API_KEY',
    });

    const effectiveBaseUrl = baseUrl || this.defaultBaseUrl;

    return getOpenAILikeModel(effectiveBaseUrl, apiKey, model);
  }
}
