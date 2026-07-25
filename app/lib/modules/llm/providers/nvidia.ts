import { BaseProvider, getOpenAILikeModel } from '~/lib/modules/llm/base-provider';
import type { ModelInfo } from '~/lib/modules/llm/types';
import type { IProviderSetting } from '~/types/model';
import type { LanguageModelV1 } from 'ai';
import { logger } from '~/utils/logger';

interface NvidiaModelsResponse {
  data: Array<{ id: string; object: string; created: number; owned_by: string }>;
}

export default class NvidiaProvider extends BaseProvider {
  name = 'Nvidia';
  getApiKeyLink = 'https://build.nvidia.com/';
  labelForGetApiKey = 'Get NVIDIA NIM API Key';

  config = {
    baseUrlKey: 'NVIDIA_API_BASE_URL',
    apiTokenKey: 'NVIDIA_API_KEY',
  };

  defaultBaseUrl = 'https://integrate.api.nvidia.com/v1';

  staticModels: ModelInfo[] = [
    {
      name: 'nvidia/llama-3.1-nemotron-70b-instruct',
      label: 'Llama 3.1 Nemotron 70B (NVIDIA)',
      provider: 'Nvidia',
      maxTokenAllowed: 128000,
    },
    {
      name: 'meta/llama-3.1-405b-instruct',
      label: 'Llama 3.1 405B (NVIDIA)',
      provider: 'Nvidia',
      maxTokenAllowed: 128000,
    },
    {
      name: 'meta/llama-3.1-70b-instruct',
      label: 'Llama 3.1 70B (NVIDIA)',
      provider: 'Nvidia',
      maxTokenAllowed: 128000,
    },
    {
      name: 'mistralai/mixtral-8x22b-instruct-v0.1',
      label: 'Mixtral 8x22B (NVIDIA)',
      provider: 'Nvidia',
      maxTokenAllowed: 64000,
    },
    {
      name: 'nvidia/nemotron-4-340b-instruct',
      label: 'Nemotron-4 340B (NVIDIA)',
      provider: 'Nvidia',
      maxTokenAllowed: 128000,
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
      defaultBaseUrlKey: 'NVIDIA_API_BASE_URL',
      defaultApiTokenKey: 'NVIDIA_API_KEY',
    });

    if (!apiKey) {
      return [];
    }

    const effectiveBaseUrl = baseUrl || this.defaultBaseUrl;

    try {
      const response = await fetch(`${effectiveBaseUrl}/models`, {
        headers: { Authorization: `Bearer ${apiKey}` },
        signal: this.createTimeoutSignal(),
      });

      if (!response.ok) {
        logger.info(`${this.name}: Could not fetch models, using static`);
        return [];
      }

      const res = (await response.json()) as NvidiaModelsResponse;
      const staticIds = new Set(this.staticModels.map((m) => m.name));

      return res.data
        .filter((m) => !staticIds.has(m.id))
        .map((m) => ({
          name: m.id,
          label: `${m.id.split('/').pop() || m.id} (NVIDIA)`,
          provider: this.name,
          maxTokenAllowed: 128000,
        }));
    } catch {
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
      defaultBaseUrlKey: 'NVIDIA_API_BASE_URL',
      defaultApiTokenKey: 'NVIDIA_API_KEY',
    });

    if (!apiKey) {
      throw new Error(`Missing NVIDIA API key`);
    }

    return getOpenAILikeModel(baseUrl || this.defaultBaseUrl, apiKey, model);
  }
}
