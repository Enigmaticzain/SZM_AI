"""PPO rollout buffer — GPU-resident trajectory storage."""
import torch


class SZMRolloutBuffer:
    """Stores parallel rollouts for PPO update.

    Parameters
    ----------
    num_envs: int
        Parallel environment count.
    num_steps: int
        Horizon length (rollout steps per update).
    obs_dim: int
        Observation dimension (default 4 for cart-pole).
    action_dim: int
        Action dimension (default 1).
    """

    def __init__(self, num_envs: int, num_steps: int, obs_dim: int = 4, action_dim: int = 1):
        self.num_envs = num_envs
        self.num_steps = num_steps
        self.step = 0

        # Pre-allocate tensors: [num_steps, num_envs, dim]
        self.obs = torch.zeros(num_steps, num_envs, obs_dim)
        self.actions = torch.zeros(num_steps, num_envs, action_dim)
        self.rewards = torch.zeros(num_steps, num_envs)
        self.dones = torch.zeros(num_steps, num_envs, dtype=torch.bool)
        self.values = torch.zeros(num_steps, num_envs)
        self.logprobs = torch.zeros(num_steps, num_envs)

    def add(self, obs, actions, rewards, dones, values, logprobs):
        """Insert step data at current step index."""
        s = self.step
        self.obs[s] = obs
        self.actions[s] = actions
        self.rewards[s] = rewards
        self.dones[s] = dones
        self.values[s] = values
        self.logprobs[s] = logprobs
        self.step += 1

    def compute_returns_and_advantages(self, last_values, gamma=0.99, gae_lambda=0.95):
        """GAE backward pass through horizon with dones mask.

        Returns
        -------
        returns : torch.Tensor  shape [num_steps, num_envs]
        advantages : torch.Tensor  shape [num_steps, num_envs]
        """
        advantages = torch.zeros(self.num_steps, self.num_envs)
        gae = 0.0
        # Iterate backward through steps
        for t in reversed(range(self.num_steps)):
            if t == self.num_steps - 1:
                next_val = last_values
            else:
                next_val = self.values[t + 1]
            # Mask: if done, bootstrap from 0 rather than next state
            delta = self.rewards[t] + gamma * next_val * (~self.dones[t]).float() - self.values[t]
            gae = delta + gamma * gae_lambda * (~self.dones[t]).float() * gae
            advantages[t] = gae
        returns = advantages + self.values
        self.advantages = advantages
        self.returns = returns
        return returns, advantages