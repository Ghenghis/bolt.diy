import { BaseProvider, getOpenAILikeModel } from '~/lib/modules/llm/base-provider';
import type { ModelInfo } from '~/lib/modules/llm/types';
import type { IProviderSetting } from '~/types/model';
import type { LanguageModelV1 } from 'ai';

export default class AzureProvider extends BaseProvider {
  name = 'Azure';
  getApiKeyLink = 'https://portal.azure.com/#view/Microsoft_Azure_ProjectOxford/CognitiveServicesHub';
  labelForGetApiKey = 'Get Azure OpenAI API Key';

  config = {
    baseUrlKey: 'AZURE_API_BASE_URL',
    apiTokenKey: 'AZURE_API_KEY',
  };

  staticModels: ModelInfo[] = [
    {
      name: 'gpt-4o',
      label: 'GPT-4o (Azure)',
      provider: 'Azure',
      maxTokenAllowed: 128000,
    },
    {
      name: 'gpt-4o-mini',
      label: 'GPT-4o Mini (Azure)',
      provider: 'Azure',
      maxTokenAllowed: 128000,
    },
    {
      name: 'gpt-4',
      label: 'GPT-4 (Azure)',
      provider: 'Azure',
      maxTokenAllowed: 8192,
    },
    {
      name: 'gpt-4-turbo',
      label: 'GPT-4 Turbo (Azure)',
      provider: 'Azure',
      maxTokenAllowed: 128000,
    },
    {
      name: 'gpt-35-turbo',
      label: 'GPT-3.5 Turbo (Azure)',
      provider: 'Azure',
      maxTokenAllowed: 16385,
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
      defaultBaseUrlKey: 'AZURE_API_BASE_URL',
      defaultApiTokenKey: 'AZURE_API_KEY',
    });

    if (!baseUrl || !apiKey) {
      throw new Error(`Missing Azure configuration. Set AZURE_API_BASE_URL and AZURE_API_KEY`);
    }

    // Azure uses deployment-specific endpoints
    const azureEndpoint = `${baseUrl}/openai/deployments/${model}/chat/completions?api-version=2024-02-01`;

    return getOpenAILikeModel(azureEndpoint, apiKey, model);
  }
}
