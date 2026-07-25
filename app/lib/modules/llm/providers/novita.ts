import { BaseProvider, getOpenAILikeModel } from '~/lib/modules/llm/base-provider';
import type { ModelInfo } from '~/lib/modules/llm/types';
import type { IProviderSetting } from '~/types/model';
import type { LanguageModelV1 } from 'ai';

export default class NovitaProvider extends BaseProvider {
  name = 'Novita';
  getApiKeyLink = 'https://novita.ai/settings/';
  labelForGetApiKey = 'Get Novita AI API Key';

  config = {
    baseUrlKey: 'NOVITA_API_BASE_URL',
    apiTokenKey: 'NOVITA_API_KEY',
  };

  defaultBaseUrl = 'https://api.novita.ai/v3/openai';

  staticModels: ModelInfo[] = [
    {
      name: 'meta-llama/llama-3.1-8b-instruct',
      label: 'Llama 3.1 8B Instruct (Novita)',
      provider: 'Novita',
      maxTokenAllowed: 8192,
    },
    {
      name: 'meta-llama/llama-3.1-70b-instruct',
      label: 'Llama 3.1 70B Instruct (Novita)',
      provider: 'Novita',
      maxTokenAllowed: 8192,
    },
    {
      name: 'meta-llama/llama-3.1-405b-instruct',
      label: 'Llama 3.1 405B Instruct (Novita)',
      provider: 'Novita',
      maxTokenAllowed: 8192,
    },
    {
      name: 'mistralai/mixtral-8x7b-instruct',
      label: 'Mixtral 8x7B Instruct (Novita)',
      provider: 'Novita',
      maxTokenAllowed: 8192,
    },
    {
      name: 'deepseek/deepseek_v3',
      label: 'DeepSeek V3 (Novita)',
      provider: 'Novita',
      maxTokenAllowed: 64000,
    },
    {
      name: 'deepseek/deepseek-r1',
      label: 'DeepSeek R1 (Novita)',
      provider: 'Novita',
      maxTokenAllowed: 64000,
    },
    {
      name: 'qwen/qwen-2.5-72b-instruct',
      label: 'Qwen 2.5 72B Instruct (Novita)',
      provider: 'Novita',
      maxTokenAllowed: 32000,
    },
    {
      name: 'nousresearch/hermes-3-llama-3.1-405b',
      label: 'Hermes 3 405B (Novita)',
      provider: 'Novita',
      maxTokenAllowed: 8192,
    },
  ];

  async getDynamicModels(
    apiKeys?: Record<string, string>,
    settings?: IProviderSetting,
    serverEnv: Record<string, string> = {},
  ): Promise<ModelInfo[]> {
    const { apiKey } = this.getProviderBaseUrlAndKey({
      apiKeys,
      providerSettings: settings,
      serverEnv,
      defaultBaseUrlKey: 'NOVITA_API_BASE_URL',
      defaultApiTokenKey: 'NOVITA_API_KEY',
    });

    if (!apiKey) {
      return [];
    }

    // Novita uses static model list primarily
    return [];
  }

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
      defaultBaseUrlKey: 'NOVITA_API_BASE_URL',
      defaultApiTokenKey: 'NOVITA_API_KEY',
    });

    if (!apiKey) {
      throw new Error(`Missing Novita API key`);
    }

    return getOpenAILikeModel(baseUrl || this.defaultBaseUrl, apiKey, model);
  }
}
