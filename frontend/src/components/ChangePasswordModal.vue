<script setup>
import { reactive, ref, watch } from 'vue'
import { NButton, NInput, NModal } from 'naive-ui'

import { useAuthStore } from '@/stores/auth'

const props = defineProps({
  show: { type: Boolean, default: false },
})
const emit = defineEmits(['update:show', 'changed'])

const auth = useAuthStore()

const form = reactive({
  currentPassword: '',
  newPassword: '',
  confirmPassword: '',
})
const busy = ref(false)
const error = ref('')

function reset() {
  form.currentPassword = ''
  form.newPassword = ''
  form.confirmPassword = ''
  error.value = ''
}

watch(
  () => props.show,
  (visible) => {
    if (visible) reset()
  },
)

function onVisibleChange(value) {
  if (!busy.value) emit('update:show', value)
}

async function submit() {
  if (busy.value) return
  error.value = ''
  if (!form.currentPassword) {
    error.value = '请输入当前密码'
    return
  }
  if (form.newPassword.length < 12) {
    error.value = '新密码至少需要 12 位'
    return
  }
  if (form.newPassword.length > 128) {
    error.value = '新密码不能超过 128 位'
    return
  }
  if (form.newPassword !== form.confirmPassword) {
    error.value = '两次输入的新密码不一致'
    return
  }
  if (form.newPassword === form.currentPassword) {
    error.value = '新密码不能与当前密码相同'
    return
  }

  busy.value = true
  try {
    await auth.changePassword(form.currentPassword, form.newPassword)
    // 由外层统一清空登录态、关闭弹窗并跳转登录页，避免弹窗先卸载导致事件丢失。
    // 成功提示统一显示在登录页（?changed=1），避免 toast 与页面提示重复。
    emit('changed')
  } catch (reason) {
    error.value = reason?.message || '修改密码失败，请稍后重试'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <n-modal
    :show="show"
    preset="card"
    title="修改登录密码"
    :style="{ width: 'min(460px, 94vw)' }"
    :closable="!busy"
    :mask-closable="!busy"
    @update:show="onVisibleChange"
  >
    <form class="password-form" @submit.prevent="submit">
      <p class="lead">
        修改后，服务端会撤销当前账号的全部登录会话，你需要用新密码重新登录。密码至少 12 位。
      </p>

      <div class="field">
        <label for="pwd-current">当前密码</label>
        <n-input
          id="pwd-current"
          v-model:value="form.currentPassword"
          type="password"
          show-password-on="click"
          placeholder="请输入当前密码"
          :maxlength="128"
          :disabled="busy"
          :input-props="{ autocomplete: 'current-password' }"
        />
      </div>

      <div class="field">
        <label for="pwd-new">新密码</label>
        <n-input
          id="pwd-new"
          v-model:value="form.newPassword"
          type="password"
          show-password-on="click"
          placeholder="至少 12 位新密码"
          :maxlength="128"
          :disabled="busy"
          :input-props="{ autocomplete: 'new-password' }"
        />
      </div>

      <div class="field">
        <label for="pwd-confirm">确认新密码</label>
        <n-input
          id="pwd-confirm"
          v-model:value="form.confirmPassword"
          type="password"
          show-password-on="click"
          placeholder="再输入一次新密码"
          :maxlength="128"
          :disabled="busy"
          :input-props="{ autocomplete: 'new-password' }"
        />
      </div>

      <p v-if="error" class="form-error" role="alert">{{ error }}</p>
      <button type="submit" class="visually-hidden" tabindex="-1" aria-hidden="true">提交</button>
    </form>

    <template #footer>
      <div class="footer">
        <span class="footer-hint">修改后需重新登录</span>
        <div class="footer-actions">
          <n-button :disabled="busy" @click="onVisibleChange(false)">取消</n-button>
          <n-button type="primary" :loading="busy" @click="submit">确认修改</n-button>
        </div>
      </div>
    </template>
  </n-modal>
</template>

<style scoped>
.password-form {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.lead {
  margin: 0;
  font-size: 12px;
  line-height: 1.75;
  color: var(--text-2);
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.field label {
  font-size: 11.5px;
  font-weight: 600;
  color: var(--text-2);
}

.form-error {
  margin: 0;
  padding: 8px 10px;
  border: 1px solid rgba(240, 97, 109, 0.28);
  border-radius: 9px;
  font-size: 11.5px;
  line-height: 1.6;
  color: #ff9b9b;
  background: rgba(240, 97, 109, 0.09);
}

html[data-theme="light"] .form-error {
  color: #b4232f;
}

.footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.footer-hint {
  font-size: 11px;
  color: var(--text-3);
}

.footer-actions {
  display: flex;
  gap: 8px;
  margin-left: auto;
}

.visually-hidden {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}
</style>
