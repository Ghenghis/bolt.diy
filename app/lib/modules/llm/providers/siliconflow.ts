import { BaseProvider, getOpenAILikeModel } from '~/lib/modules/llm/base-provider';
import type { ModelInfo } from '~/lib/modules/llm/types';
import type { IProviderSetting } from '~/types/model';
import type { LanguageModelV1 } from 'ai';
import { logger } from '~/utils/logger';

interface SiliconFlowModelsResponse {
  data: Array<{ id: string; object: string; created: number; owned_by: string }>;
}

export default class SiliconFlowProvider extends BaseProvider {
  name = 'SiliconFlow';
  getApiKeyLink = 'https://cloud.siliconflow.cn/account/ak';
  labelForGetApiKey = 'Get SiliconFlow API Key';

  config = {
    baseUrlKey: 'SILICONFLOW_API_BASE_URL',
    apiTokenKey: 'SILICONFLOW_API_KEY',
  };

  // Default base URL for SiliconFlow
  defaultBaseUrl = 'https://api.siliconflow.cn/v1';

  staticModels: ModelInfo[] = [
    {
      name: 'deepseek-ai/DeepSeek-V3',
      label: 'DeepSeek V3 (SiliconFlow)',
      provider: 'SiliconFlow',
      maxTokenAllowed: 64000,
    },
    {
      name: 'deepseek-ai/DeepSeek-R1',
      label: 'DeepSeek R1 (SiliconFlow)',
      provider: 'SiliconFlow',
      maxTokenAllowed: 64000,
    },
    {
      name: 'deepseek-ai/DeepSeek-V2.5',
      label: 'DeepSeek V2.5 (SiliconFlow)',
      provider: 'SiliconFlow',
      maxTokenAllowed: 32000,
    },
    {
      name: 'Qwen/Qwen2.5-72B-Instruct',
      label: 'Qwen2.5 72B (SiliconFlow)',
      provider: 'SiliconFlow',
      maxTokenAllowed: 32000,
    },
    {
      name: 'Qwen/Qwen2.5-32B-Instruct',
      label: 'Qwen2.5 32B (SiliconFlow)',
      provider: 'SiliconFlow',
      maxTokenAllowed: 32000,
    },
    {
      name: 'meta-llama/Llama-3.3-70B-Instruct',
      label: 'Llama 3.3 70B (SiliconFlow)',
      provider: 'SiliconFlow',
      maxTokenAllowed: 32000,
    },
    {
      name: 'THUDM/glm-4-9b-chat',
      label: 'GLM-4 9B (SiliconFlow)',
      provider: 'SiliconFlow',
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
      defaultBaseUrlKey: 'SILICONFLOW_API_BASE_URL',
      defaultApiTokenKey: 'SILICONFLOW_API_KEY',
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

      const res = (await response.json()) as SiliconFlowModelsResponse;

      // Filter to only include models we don't already have in staticModels
      const staticModelIds = new Set(this.staticModels.map((m) => m.name));

      return res.data
        .filter((model) => !staticModelIds.has(model.id))
        .map((model) => ({
          name: model.id,
          label: `${model.id.split('/').pop() || model.id} (SiliconFlow)`,
          provider: this.name,
          maxTokenAllowed: 32000,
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
      defaultBaseUrlKey: 'SILICONFLOW_API_BASE_URL',
      defaultApiTokenKey: 'SILICONFLOW_API_KEY',
    });

    if (!apiKey) {
      throw new Error(`Missing API key for ${this.name} provider`);
    }

    const effectiveBaseUrl = baseUrl || this.defaultBaseUrl;

    return getOpenAILikeModel(effectiveBaseUrl, apiKey, model);
  }
}
