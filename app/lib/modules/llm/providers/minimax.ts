import { BaseProvider, getOpenAILikeModel } from '~/lib/modules/llm/base-provider';
import type { ModelInfo } from '~/lib/modules/llm/types';
import type { IProviderSetting } from '~/types/model';
import type { LanguageModelV1 } from 'ai';
import { logger } from '~/utils/logger';

interface MiniMaxModelsResponse {
  data: Array<{ id: string }>;
}

export default class MiniMaxProvider extends BaseProvider {
  name = 'MiniMax';
  getApiKeyLink = 'https://www.minimaxi.com/user-center/basic-information/interface-key';
  labelForGetApiKey = 'Get MiniMax API Key';

  config = {
    baseUrlKey: 'MINIMAX_API_BASE_URL',
    apiTokenKey: 'MINIMAX_API_KEY',
  };

  // Default base URL for MiniMax
  defaultBaseUrl = 'https://api.minimaxi.chat/v1';

  staticModels: ModelInfo[] = [
    {
      name: 'MiniMax-M2.7-highspeed',
      label: 'MiniMax M2.7 Highspeed',
      provider: 'MiniMax',
      maxTokenAllowed: 64000,
    },
    {
      name: 'MiniMax-Text-01',
      label: 'MiniMax Text 01',
      provider: 'MiniMax',
      maxTokenAllowed: 64000,
    },
    {
      name: 'MiniMax-M1.5-PRO',
      label: 'MiniMax M1.5 PRO',
      provider: 'MiniMax',
      maxTokenAllowed: 32000,
    },
    {
      name: 'abab6.5',
      label: 'Abab 6.5',
      provider: 'MiniMax',
      maxTokenAllowed: 32000,
    },
    {
      name: 'abab6',
      label: 'Abab 6',
      provider: 'MiniMax',
      maxTokenAllowed: 32000,
    },
  ];

  async getDynamicModels(
    apiKeys?: Record<string, string>,
    settings?: IProviderSetting,
    serverEnv: Record<string, string> = {},
  ): Promise<ModelInfo[]> {
    const { baseUrl, apiKey } = this.getProviderBaseUrlAndKey({
      apiKeys,
      providerSettings: settings,
      serverEnv,
      defaultBaseUrlKey: 'MINIMAX_API_BASE_URL',
      defaultApiTokenKey: 'MINIMAX_API_KEY',
    });

    if (!apiKey) {
      return [];
    }

    const effectiveBaseUrl = baseUrl || this.defaultBaseUrl;

    try {
      const response = await fetch(`${effectiveBaseUrl}/models`, {
        headers: {
          Authorization: `Bearer ${apiKey}`,
        },
        signal: this.createTimeoutSignal(),
      });

      if (!response.ok) {
        logger.info(`${this.name}: Could not fetch /models endpoint, using static models`);
        return [];
      }

      const res = (await response.json()) as MiniMaxModelsResponse;

      // Filter to only include models we don't already have in staticModels
      const staticModelIds = new Set(this.staticModels.map((m) => m.name));

      return res.data
        .filter((model) => !staticModelIds.has(model.id))
        .map((model) => ({
          name: model.id,
          label: `${model.id} (MiniMax)`,
          provider: this.name,
          maxTokenAllowed: 64000,
        }));
    } catch (error) {
      logger.info(`${this.name}: Could not fetch /models endpoint, using static models`, error);
      return [];
    }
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
      defaultBaseUrlKey: 'MINIMAX_API_BASE_URL',
      defaultApiTokenKey: 'MINIMAX_API_KEY',
    });

    if (!apiKey) {
      throw new Error(`Missing API key for ${this.name} provider`);
    }

    const effectiveBaseUrl = baseUrl || this.defaultBaseUrl;

    return getOpenAILikeModel(effectiveBaseUrl, apiKey, model);
  }
}
