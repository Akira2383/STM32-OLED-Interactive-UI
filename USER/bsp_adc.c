#include "bsp_adc.h"
#include "stm32f10x_adc.h"
#include "core_cm3.h"

static volatile u16 adc_buffer[ADC_SAMPLE_COUNT];
static volatile u8 write_idx;
static volatile u8 samples_stored;

void ADC_Sampling_Init(void)
{
    GPIO_InitTypeDef GPIO_InitStructure;
    ADC_InitTypeDef ADC_InitStructure;

    RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA | RCC_APB2Periph_ADC1, ENABLE);
    RCC_ADCCLKConfig(RCC_PCLK2_Div6);

    GPIO_InitStructure.GPIO_Pin = GPIO_Pin_0;
    GPIO_InitStructure.GPIO_Mode = GPIO_Mode_AIN;
    GPIO_Init(GPIOA, &GPIO_InitStructure);

    ADC_InitStructure.ADC_Mode = ADC_Mode_Independent;
    ADC_InitStructure.ADC_ScanConvMode = DISABLE;
    ADC_InitStructure.ADC_ContinuousConvMode = ENABLE;
    ADC_InitStructure.ADC_ExternalTrigConv = ADC_ExternalTrigConv_None;
    ADC_InitStructure.ADC_DataAlign = ADC_DataAlign_Right;
    ADC_InitStructure.ADC_NbrOfChannel = 1;
    ADC_Init(ADC1, &ADC_InitStructure);
    ADC_RegularChannelConfig(ADC1, ADC_Channel_0, 1, ADC_SampleTime_55Cycles5);

    ADC_Cmd(ADC1, ENABLE);
    ADC_ResetCalibration(ADC1);
    while(ADC_GetResetCalibrationStatus(ADC1));
    ADC_StartCalibration(ADC1);
    while(ADC_GetCalibrationStatus(ADC1));

    /* Injected group reads the internal temperature sensor and Vrefint
       without disturbing the continuous regular conversion on PA0. */
    ADC_TempSensorVrefintCmd(ENABLE);
    ADC_InjectedSequencerLengthConfig(ADC1, 2);
    ADC_InjectedChannelConfig(ADC1, ADC_Channel_17, 1, ADC_SampleTime_239Cycles5);
    ADC_InjectedChannelConfig(ADC1, ADC_Channel_16, 2, ADC_SampleTime_239Cycles5);

    ADC_SoftwareStartConvCmd(ADC1, ENABLE);
}

u8 ADC_ReadInternal(u16 *temp_raw, u16 *vref_raw)
{
    u32 timeout = 200000u;

    if (temp_raw == 0 || vref_raw == 0)
    {
        return 0;
    }

    ADC_ClearFlag(ADC1, ADC_FLAG_JEOC);
    ADC_SoftwareStartInjectedConvCmd(ADC1, ENABLE);
    while (ADC_GetFlagStatus(ADC1, ADC_FLAG_JEOC) == RESET)
    {
        if (--timeout == 0)
        {
            return 0;
        }
    }

    *vref_raw = ADC_GetInjectedConversionValue(ADC1, ADC_InjectedChannel_1);
    *temp_raw = ADC_GetInjectedConversionValue(ADC1, ADC_InjectedChannel_2);
    ADC_ClearFlag(ADC1, ADC_FLAG_JEOC);
    return 1;
}

void ADC_SampleTick(void)
{
    if (ADC_GetFlagStatus(ADC1, ADC_FLAG_EOC) == RESET)
    {
        return;
    }

    adc_buffer[write_idx] = ADC_GetConversionValue(ADC1);
    write_idx = (u8)((write_idx + 1) & (ADC_SAMPLE_COUNT - 1));
    if (samples_stored < ADC_SAMPLE_COUNT)
    {
        samples_stored++;
    }
}

u8 ADC_IsBufferReady(void)
{
    return samples_stored >= ADC_SAMPLE_COUNT;
}

void ADC_CopySamples(u16 samples[ADC_SAMPLE_COUNT])
{
    u32 primask = __get_PRIMASK();
    u8 start;
    u8 i;

    __disable_irq();
    start = write_idx;
    for (i = 0; i < ADC_SAMPLE_COUNT; i++)
    {
        samples[i] = adc_buffer[(start + i) & (ADC_SAMPLE_COUNT - 1)];
    }
    __set_PRIMASK(primask);
}
