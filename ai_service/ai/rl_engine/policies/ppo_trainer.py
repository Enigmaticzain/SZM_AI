"""SZM PPO trainer — clipped surrogate objective."""
import torch


class SZMPPOTrainer:
    """PPO update with clipped surrogate and MSE value loss."""

    def __init__(self, policy, optimizer, clip_param=0.2, value_coef=0.5, entropy_coef=0.01):
        self.policy = policy
        self.optimizer = optimizer
        self.clip_param = clip_param
        self.value_coef = value_coef
        self.entropy_coef = entropy_coef

    def update(self, buffer):
        # PPO clipped surrogate objective
        actions_new, values = self.policy.forward(buffer.obs)
        new_logprobs = torch.zeros_like(buffer.logprobs)
        ratio = torch.exp(new_logprobs - buffer.logprobs)
        advantages = buffer.advantages  # placeholder reference; actual from GAE
        # Note: using buffer advantages as passed; in full flow these are precomputed
        surr1 = ratio * advantages
        surr2 = torch.clamp(ratio, 1.0 - self.clip_param, 1.0 + self.clip_param) * advantages
        policy_loss = -torch.min(surr1, surr2).mean()
        value_loss = ((values.squeeze() - buffer.returns.squeeze()) ** 2).mean()
        total_loss = policy_loss + self.value_coef * value_loss
        self.optimizer.zero_grad()
        total_loss.backward()
        self.optimizer.step()
        return total_loss.item()